"""The recovery agent: Claude reads one overdue case and picks the next step.

Claude sees only the case view (scans, messages, worker status, days overdue), never the hidden
truth. It returns one action, a one-line reason, and the message to send (to the worker or the
foreman) when the action is a chase. The guardrails in recovery/policy.py run after it.

Answers are cached in data/claude/<setup>.json, keyed by a hash of the view, so the demo and the
tests replay recorded runs. Refresh with `python3 -m recovery.agent --live` (needs
ANTHROPIC_API_KEY and the `anthropic` package; the `claude runs` GitHub Action does this).
"""

from __future__ import annotations

import hashlib
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "claude")
MODEL = "claude-opus-5-5"

SYSTEM = """You help the tool crib attendant on a large construction project recover overdue tools.
Three job sites share one crib system. For one overdue checkout you see what the attendant sees:
the tool and its value, who has it, scans, messages from the worker or foreman, and what has been
done so far. Pick exactly one next step:

- remind_worker: send the worker a reminder.
- escalate_foreman: ask the worker's foreman to find the tool.
- reconcile_transfer: the tool moved to another site's crib or crew; update the record and close.
- close_returned: a scan at this site's own crib shows the tool is back; close the checkout.
- extend_due: the foreman says the crew still needs it for a task; move the due day.
- flag_lost: send to the attendant for approval as lost (replacement and possible charge-back).
- wait: nothing to do today (someone is already bringing it back, or the foreman needs more time).

Crib policy:
- A scan at this site's own crib means it is back, whatever any message says. Never chase it.
- Only a scan at another site's crib, a transfer request, or a message that says the tool moved to
  another site counts as a transfer. A scan in a laydown yard or work area is not a return.
- Safety items (gas detectors, harnesses, hoists, calibrated torque tools) go to the foreman on the
  first day overdue. So does any tool whose worker has rotated off the site; never message a
  worker who has left.
- Otherwise remind the worker first, then escalate to the foreman if it is still out.
- If a safety item is already with the foreman and the worker (still on site) has had no reminder,
  send the worker one reminder too.
- The foreman is asked once. After that, wait (the attendant follows up in person at the crib)
  until the tool is back, moved, extended, or meets the lost rule below.
- Flag as lost only when the foreman has been asked and either says it cannot be found, or the tool
  is 10 or more days overdue and 3 or more days have passed since the foreman was asked with no
  sign of it. A worker saying it is lost is not enough until the foreman has looked.
- A charge-back is never automatic; flag_lost only sends it to the attendant.

When the step is remind_worker or escalate_foreman, write the message: two short sentences, plain,
polite, naming the tool, its asset number (case id) and what you need. Otherwise message is empty.
Refer to people by their ID or role (the worker, the foreman), never as he or she."""

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["remind_worker", "escalate_foreman", "reconcile_transfer",
                                               "close_returned", "extend_due", "flag_lost", "wait"]},
        "reason": {"type": "string"},
        "message": {"type": "string"},
    },
    "required": ["action", "reason", "message"],
    "additionalProperties": False,
}


def key(view: dict) -> str:
    """Cache key: the case view plus the system prompt, so a prompt change re-asks Claude."""
    blob = SYSTEM + json.dumps(view, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def render(view: dict) -> str:
    return "Overdue checkout:\n" + json.dumps(view, indent=1)


def call_claude(view: dict) -> dict:
    import anthropic  # only needed for live runs

    client = anthropic.Anthropic()
    t0 = time.time()
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        messages=[{"role": "user", "content": render(view)}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"refused for {view['case_id']}")
    text = next(b.text for b in resp.content if b.type == "text")
    out = json.loads(text)
    out["usage"] = {"model": resp.model, "input_tokens": resp.usage.input_tokens,
                    "output_tokens": resp.usage.output_tokens, "seconds": round(time.time() - t0, 2)}
    return out


class Agent:
    """Callable decide(view) backed by a cache file; live=True calls Claude on a miss."""

    def __init__(self, name: str, live: bool = False):
        self.path = os.path.join(CACHE, f"{name}.json")
        self.live = live
        self.cache = json.load(open(self.path)) if os.path.exists(self.path) else {}
        self.misses = 0

    def __call__(self, view: dict):
        k = key(view)
        if k not in self.cache:
            if not self.live:
                self.misses += 1
                return "wait", "no recorded answer", None
            self.cache[k] = call_claude(view)
            self.save()
        a = self.cache[k]
        return a["action"], a["reason"], a["message"] or None

    def save(self) -> None:
        os.makedirs(CACHE, exist_ok=True)
        with open(self.path, "w") as f:
            json.dump(self.cache, f, indent=1, sort_keys=True)


def cost(cache: dict) -> dict:
    """Token use and dollar cost of the recorded calls (list price per million tokens)."""
    price_in, price_out = 4.0, 20.0  # claude-opus-5-5 list price per million tokens
    calls = [v["usage"] for v in cache.values() if "usage" in v]
    tin = sum(u["input_tokens"] for u in calls)
    tout = sum(u["output_tokens"] for u in calls)
    usd = tin / 1e6 * price_in + tout / 1e6 * price_out
    secs = sorted(u["seconds"] for u in calls)
    return {"calls": len(calls), "input_tokens": tin, "output_tokens": tout,
            "usd_total": round(usd, 2), "usd_per_call": round(usd / len(calls), 4) if calls else None,
            "median_seconds": secs[len(secs) // 2] if secs else None}


if __name__ == "__main__":
    import argparse

    from recovery import sim

    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    agent = Agent("sim", live=a.live)
    res = sim.run(agent, "daily")
    print("misses", agent.misses, sim.summarize(res)["All"])
