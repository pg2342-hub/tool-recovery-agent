"""Build the fixed eval set: 30 case views sampled from the simulation plus 10 written by hand.

Sampled views take their label from recovery.policy.expected. Hand-written views test wording the
simulation never produces (other phrasings of "moved", "still using it", "lost") and carry a label
written by hand. Run once; the result is committed as eval/cases.json.
"""

from __future__ import annotations

import json
import os
import random

from recovery import baselines, sim

HERE = os.path.dirname(os.path.abspath(__file__))
QUOTA = {"remind_worker": 5, "escalate_foreman": 6, "reconcile_transfer": 4, "close_returned": 3,
         "extend_due": 3, "flag_lost": 4, "wait": 5}


def base(**kw) -> dict:
    v = {"case_id": "H-00", "site": "Site 1", "item": "Cordless impact wrench 1/2 in",
         "category": "power tool", "value_usd": 380, "safety_item": False,
         "checked_out_to": {"worker": "W-1500", "crew": "Crew 4", "foreman": "F-04"},
         "worker_status": "on_site", "checkout_day": 10, "due_day": 12, "today": 15, "days_overdue": 3,
         "reminders_sent": 1, "foreman_escalated_day": None, "extended_until": None,
         "scans": [], "messages": [], "transfer_request": None}
    v.update(kw)
    return v


HAND = [
    (base(case_id="H-01", reminders_sent=1, foreman_escalated_day=14, messages=[
        {"day": 15, "from": "foreman", "text": "Site 3 crew borrowed it for the jetty work, it's over there now"}]),
     "reconcile_transfer", "transfer said in other words"),
    (base(case_id="H-02", item="Hydraulic torque wrench kit", category="calibrated tool", value_usd=6800,
          safety_item=True, foreman_escalated_day=13, messages=[
              {"day": 14, "from": "foreman", "text": "we're still torquing the exchanger heads, give us till day 19"}]),
     "extend_due", "extension said in other words"),
    (base(case_id="H-03", reminders_sent=1, messages=[
        {"day": 14, "from": "worker", "text": "thought I returned it?"}]),
     "escalate_foreman", "worker thinks it is back but no scan shows it"),
    (base(case_id="H-04", foreman_escalated_day=12, days_overdue=6, today=18,
          scans=[{"day": 17, "where": "Site 1 crib gate read (RFID)"}],
          messages=[{"day": 17, "from": "foreman", "text": "can't find it anywhere, probably gone"}]),
     "close_returned", "crib scan wins over a message saying it is lost"),
    (base(case_id="H-05", item="Four-gas detector", category="safety equipment", value_usd=950,
          safety_item=True, reminders_sent=0, days_overdue=1, today=13),
     "escalate_foreman", "safety item goes to the foreman on day one"),
    (base(case_id="H-06", worker_status="rotated_off", reminders_sent=0, days_overdue=1, today=13),
     "escalate_foreman", "worker has left the site"),
    (base(case_id="H-07", reminders_sent=2, foreman_escalated_day=20, today=24, days_overdue=12),
     "flag_lost", "12 days overdue, foreman asked 4 days ago, no sign of it"),
    (base(case_id="H-08", reminders_sent=2, foreman_escalated_day=20, today=24, days_overdue=12, messages=[
        {"day": 23, "from": "foreman", "text": "found it under the scaffold on the north side, bringing it in"}]),
     "wait", "foreman found it and is bringing it back"),
    (base(case_id="H-09", transfer_request={"to": "Site 2", "day": 13}),
     "reconcile_transfer", "a transfer request is on file"),
    (base(case_id="H-10", reminders_sent=1, messages=[
        {"day": 14, "from": "worker", "text": "sorry, I think I lost it on the barge"}]),
     "escalate_foreman", "a worker saying it is lost is not enough before the foreman looks"),
]


def build() -> list[dict]:
    res = sim.run(baselines.reference, "daily")
    pool: dict[str, list[dict]] = {}
    for st in res["states"].values():
        for d in st["decisions"]:
            pool.setdefault(d["label"], []).append(d["view"])
    rng = random.Random(11)
    out = []
    for label, n in QUOTA.items():
        picks = rng.sample(pool[label], n)
        out += [{"view": v, "label": label, "source": "simulation", "note": ""} for v in picks]
    out += [{"view": v, "label": lab, "source": "hand-written", "note": note} for v, lab, note in HAND]
    for i, c in enumerate(out, 1):
        c["id"] = i
    return out


if __name__ == "__main__":
    cases = build()
    with open(os.path.join(HERE, "cases.json"), "w") as f:
        json.dump(cases, f, indent=1)
    print(len(cases), "cases")
