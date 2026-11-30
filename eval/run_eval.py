"""Score each setup on the 40 fixed cases, and run the four-week simulation for each setup.

Gate for the agent: at least 36 of 40 right on every one of 3 runs, and zero critical errors
(a charge-back for a tool that is not lost, or a case closed while the tool is still missing).
Claude's answers are read from data/claude/; `--live` fills missing ones (needs ANTHROPIC_API_KEY).
"""

from __future__ import annotations

import argparse
import json
import os

from recovery import agent as agent_mod
from recovery import baselines, sim
from recovery.policy import critical

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
GATE_MIN, RUNS = 36, 3


def score(cases, decide) -> dict:
    rows = []
    for c in cases:
        action, reason, msg = decide(c["view"])
        crit = critical(action, c["label"])
        rows.append({"id": c["id"], "label": c["label"], "action": action, "reason": reason,
                     "message": msg, "pass": action == c["label"], "critical": crit})
    return {"passed": sum(r["pass"] for r in rows), "critical": sum(1 for r in rows if r["critical"]),
            "total": len(rows), "rows": rows}


def main(live: bool = False) -> dict:
    cases = json.load(open(os.path.join(HERE, "cases.json")))
    out = {"gate": {"min_pass": GATE_MIN, "of": len(cases), "runs": RUNS, "max_critical": 0},
           "cases": cases, "setups": {}}
    out["setups"]["aging_rules"] = {"runs": [score(cases, baselines.rules)]}
    out["setups"]["scan_rules"] = {"runs": [score(cases, baselines.scan_rules)]}
    claude_runs, missing = [], 0
    for i in range(1, RUNS + 1):
        ag = agent_mod.Agent(f"eval_run{i}", live=live)
        claude_runs.append(score(cases, ag))
        missing += ag.misses
    out["setups"]["claude"] = {"runs": claude_runs, "missing_answers": missing}
    for name, s in out["setups"].items():
        s["go"] = (s.get("missing_answers", 0) == 0 and len(s["runs"]) == RUNS
                   and all(r["passed"] >= GATE_MIN and r["critical"] == 0 for r in s["runs"]))
        if name in ("aging_rules", "scan_rules"):   # one run: they are deterministic
            r = s["runs"][0]
            s["go"] = r["passed"] >= GATE_MIN and r["critical"] == 0

    sims = {}
    sim_agent = agent_mod.Agent("sim", live=live)
    for name, fn, setup in (("weekly_report", baselines.rules, "weekly"),
                            ("daily_rules", baselines.rules, "daily"),
                            ("scan_rules", baselines.scan_rules, "daily"),
                            ("claude", sim_agent, "daily")):
        res = sim.run(fn, setup)
        sims[name] = {"summary": sim.summarize(res), "series": res["series"]}
        if name == "claude":
            sims[name]["missing_answers"] = sim_agent.misses
            sims[name]["examples"] = _examples(res)
    out["simulation"] = sims
    caches = {}
    for f in sorted(os.listdir(agent_mod.CACHE)) if os.path.isdir(agent_mod.CACHE) else []:
        if f.endswith(".json"):
            caches.update(json.load(open(os.path.join(agent_mod.CACHE, f))))
    out["cost"] = agent_mod.cost(caches)
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, "results.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out


def _examples(res) -> list[dict]:
    """A few drafted messages and decisions from the agent's simulated month, one per action."""
    seen, ex = set(), []
    for c in res["cases"]:
        for d in res["states"][c["case_id"]]["decisions"]:
            if d["final"] not in seen:
                seen.add(d["final"])
                ex.append({"case_id": c["case_id"], "site": c["site"], "item": c["item"],
                           "day": d["day"], "action": d["final"], "label": d["label"],
                           "reason": d["reason"], "message": d["message"], "blocked": d["blocked"],
                           "messages_seen": d["view"]["messages"], "scans_seen": d["view"]["scans"]})
    return ex


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    r = main(a.live)
    for name, s in r["setups"].items():
        print(name, [(x["passed"], x["critical"]) for x in s["runs"]], "GO" if s["go"] else "NO-GO",
              "missing", s.get("missing_answers", 0))
    for name, s in r["simulation"].items():
        a_ = s["summary"]["All"]
        print(name, {k: a_[k] for k in ("recovered", "recovered_value", "wrong_charges", "closed_wrongly",
                                        "open", "open_value", "chases", "avg_days_to_recover")})
    print("cost", r["cost"])
