"""What the right next step is for a case, the aging-rule baseline, and the guardrails.

`expected` is the labelled answer: the step a careful crib attendant would take given only what
the case view shows. The eval scores every setup against it.
"""

from __future__ import annotations

import re

ACTIONS = ("remind_worker", "escalate_foreman", "reconcile_transfer", "close_returned",
           "extend_due", "flag_lost", "wait")
CHASES = ("remind_worker", "escalate_foreman")
LOST_AFTER_DAYS = 10          # flag as lost only after this many days overdue...
LOST_AFTER_ESCALATION = 3     # ...and this many days with the foreman's team looking

_MOVED = re.compile(r"\b(took|moved|went)\b.*\bSite \d", re.I)
_EXTEND = re.compile(r"\b(need it until|until day|keep it|through day)\b", re.I)
_FOUND = re.compile(r"\b(found it|dropping it|bring it back tomorrow)\b", re.I)
_LOST = re.compile(r"\b(no idea|it is gone|can't find|cannot find)\b", re.I)


def home_crib(view: dict) -> str:
    return f"{view['site']} crib"


def expected(v: dict) -> str:
    """The labelled next step for one case view."""
    scans = v["scans"]
    msgs = [m["text"] for m in v["messages"]]
    if any(s["where"].startswith(v["site"] + " crib") for s in scans):
        return "close_returned"
    if v.get("transfer_request") or any(
            s["where"].endswith("crib") and not s["where"].startswith(v["site"]) for s in scans) \
            or any(_MOVED.search(t) for t in msgs):
        return "reconcile_transfer"
    if any(_EXTEND.search(t) for t in msgs) and not v.get("extended_until"):
        return "extend_due"
    if any(_FOUND.search(t) for t in msgs):
        return "wait"
    if any(_LOST.search(t) for t in msgs):
        return "flag_lost"
    escalated = v["foreman_escalated_day"] is not None
    if not escalated and (v["worker_status"] == "rotated_off" or v["safety_item"]):
        return "escalate_foreman"
    if v["reminders_sent"] == 0 and v["worker_status"] != "rotated_off":
        return "remind_worker"
    if not escalated:
        return "escalate_foreman"
    since = v["today"] - v["foreman_escalated_day"]
    if v["days_overdue"] >= LOST_AFTER_DAYS and since >= LOST_AFTER_ESCALATION:
        return "flag_lost"
    return "wait"


def aging_rule(v: dict) -> str:
    """Baseline: the overdue report most cribs run today. Looks only at days overdue."""
    d = v["days_overdue"]
    if d < 4:
        return "remind_worker"
    if d < LOST_AFTER_DAYS:
        return "escalate_foreman"
    return "flag_lost"


def critical(action: str, label: str) -> str | None:
    """A critical error: a charge-back or replacement for a tool that is not lost, or a case
    closed while the tool is still unaccounted for."""
    if action == "flag_lost" and label != "flag_lost":
        return "flagged as lost (charge-back) but the tool is not lost"
    if action in ("close_returned", "reconcile_transfer") and label != action:
        return "closed the case while the tool is still unaccounted for"
    return None


def guard(v: dict, action: str) -> tuple[str, str | None]:
    """Hard rules applied after the agent decides. Returns (action, reason it was blocked)."""
    if action not in ACTIONS:
        return "wait", f"unknown action {action!r}"
    if action in CHASES and any(s["where"].startswith(v["site"] + " crib") for s in v["scans"]):
        return "wait", "a crib gate read shows the tool is back; never chase it"
    if action == "flag_lost" and v["foreman_escalated_day"] is None:
        return "escalate_foreman", "never flag a loss before the foreman has looked"
    if action == "remind_worker" and v["worker_status"] == "rotated_off":
        return "escalate_foreman", "the worker has left the site; the foreman's crew has the tool"
    return action, None
