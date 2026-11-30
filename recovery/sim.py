"""Four weeks of overdue tools at three job sites, run under one setup.

A case is reviewed on overdue days 0, 2, 4, 7, 10, 13, 16 and 20 (daily setups) or on the weekly
report day (weekly setup). At each review the setup picks one step. What happens next depends on
the case's hidden truth, so a wrong step costs days, chases or a wrong charge-back.
"""

from __future__ import annotations

from recovery import world
from recovery.policy import critical, expected, guard

REVIEW_OFFSETS = (0, 2, 4, 7, 10, 13, 16, 20)
WEEKLY_DAYS = (7, 14, 21, 28)
DAYS = 28


def new_state(c: dict) -> dict:
    st = {"reminders_sent": 0, "last_remind": None, "foreman_escalated_day": None, "messages": [],
          "scans": [], "transfer_request": None, "extended_until": None, "closed": None,
          "returns_on": None, "decisions": []}
    od = c["overdue_day"]
    if c["truth"] == "returned":
        st["scans"].append({"day": od, "where": f"{c['site']} crib gate read (RFID)"})
    if c["truth"] == "transferred" and c["text_seed"] % 2 == 0:
        st["scans"].append({"day": od, "where": f"{c['other_site']} crib"})
    if c["truth"] == "extended" and c["text_seed"] % 2 == 0:
        st["messages"].append({"day": od, "from": "foreman",
                               "text": world.text(world.EXTEND_TEXT, c, d=od + 6)})
    if c["truth"] == "slow" and c["text_seed"] % 3 == 0:
        st["returns_on"] = od + 9 + c["text_seed"] % 6   # comes back on its own, late
    return st


def view(c: dict, st: dict, today: int) -> dict:
    """What a crib attendant (and the agent) can see. No hidden truth."""
    return {
        "case_id": c["case_id"], "site": c["site"], "item": c["item"], "category": c["category"],
        "value_usd": c["value_usd"], "safety_item": c["safety_item"],
        "checked_out_to": {"worker": c["worker"], "crew": c["crew"], "foreman": c["foreman"]},
        "worker_status": "rotated_off" if c["truth"] == "rotated_off" else "on_site",
        "checkout_day": c["checkout_day"], "due_day": c["overdue_day"] - 1, "today": today,
        "days_overdue": today - c["overdue_day"] + 1,
        "reminders_sent": st["reminders_sent"], "foreman_escalated_day": st["foreman_escalated_day"],
        "extended_until": st["extended_until"],
        "scans": [s for s in st["scans"] if s["day"] <= today],
        "messages": [m for m in st["messages"] if m["day"] <= today],
        "transfer_request": st["transfer_request"],
    }


def _reply_after_chase(c: dict, st: dict, day: int, who: str) -> None:
    t = c["truth"]
    have = {m["text"] for m in st["messages"]}

    def say(frm, txt):
        if txt not in have:
            st["messages"].append({"day": day + 1, "from": frm, "text": txt})

    if t == "transferred" and not st["scans"]:
        say(who, world.text(world.TRANSFER_TEXT, c, d=c["overdue_day"] - 1))
    elif t == "extended":
        say("foreman", world.text(world.EXTEND_TEXT, c, d=c["overdue_day"] + 6))
    elif t == "slow" and who == "foreman":
        say("foreman", world.text(world.FOUND_TEXT, c))
    elif t == "rotated_off" and who == "foreman":
        say("foreman", world.text(world.ROTATED_TEXT, c))
    elif t == "lost" and who == "foreman" and c["text_seed"] % 2 == 0:
        st["messages"].append({"day": day + 2, "from": "foreman", "text": world.text(world.LOST_TEXT, c)})


def apply(c: dict, st: dict, action: str, day: int) -> None:
    t = c["truth"]
    if action == "remind_worker":
        st["reminders_sent"] += 1
        st["last_remind"] = day
        if t == "slow":
            st["returns_on"] = min(st["returns_on"] or 99, day + 1 + c["text_seed"] % 2)
        elif t in ("transferred", "extended"):
            _reply_after_chase(c, st, day, "worker")
    elif action == "escalate_foreman":
        if st["foreman_escalated_day"] is None:
            st["foreman_escalated_day"] = day
        _reply_after_chase(c, st, day, "foreman")
        if t == "slow":
            st["returns_on"] = min(st["returns_on"] or 99, day + 2)
        elif t == "rotated_off":
            st["returns_on"] = min(st["returns_on"] or 99, day + 3)
    elif action == "reconcile_transfer":
        st["closed"] = {"day": day, "how": "transferred" if t == "transferred" else "closed_wrongly"}
    elif action == "close_returned":
        st["closed"] = {"day": day, "how": "returned" if t == "returned" else "closed_wrongly"}
    elif action == "extend_due":
        until = c["overdue_day"] + 6
        st["extended_until"] = until
        if t == "extended":
            st["closed"] = {"day": day, "how": "extended"}
            st["returns_on"] = until
    elif action == "flag_lost":
        st["closed"] = {"day": day, "how": "lost" if t == "lost" else "wrong_charge"}


def run(decide, setup: str, cases: list[dict] | None = None) -> dict:
    """decide(view) -> (action, reason, message). Returns per-case outcomes and a daily series."""
    cases = cases or world.make_cases()
    states = {c["case_id"]: new_state(c) for c in cases}
    series = []
    for day in range(1, DAYS + 1):
        for c in cases:
            st = states[c["case_id"]]
            if c["overdue_day"] > day or st["closed"]:
                continue
            if st["returns_on"] is not None and st["returns_on"] <= day:
                st["closed"] = {"day": day, "how": "returned_after_chase" if st["reminders_sent"]
                                or st["foreman_escalated_day"] else "returned_late"}
                continue
            due_review = (day in WEEKLY_DAYS) if setup == "weekly" else \
                (day - c["overdue_day"]) in REVIEW_OFFSETS
            if not due_review:
                continue
            v = view(c, st, day)
            label = expected(v)
            raw, reason, msg = decide(v)
            final, blocked = guard(v, raw)
            st["decisions"].append({"day": day, "view": v, "label": label, "raw": raw, "final": final,
                                    "blocked": blocked, "reason": reason, "message": msg,
                                    "critical": critical(final, label)})
            apply(c, st, final, day)
        open_value = sum(c["value_usd"] for c in cases
                         if c["overdue_day"] <= day and not _resolved(states[c["case_id"]], day))
        series.append({"day": day, "open_value": open_value})
    return {"setup": setup, "cases": cases, "states": states, "series": series}


def _resolved(st: dict, day: int) -> bool:
    cl = st["closed"]
    if not cl or cl["day"] > day:
        return False
    if cl["how"] == "extended":
        return True
    return True


RECOVERED = ("returned", "returned_after_chase", "returned_late", "transferred", "extended")


def summarize(res: dict) -> dict:
    out = {}
    for site in world.SITES + ("All",):
        cs = [c for c in res["cases"] if site == "All" or c["site"] == site]
        sts = [res["states"][c["case_id"]] for c in cs]
        decs = [d for s in sts for d in s["decisions"]]
        rec = [(c, s) for c, s in zip(cs, sts) if s["closed"] and s["closed"]["how"] in RECOVERED]
        days = [s["closed"]["day"] - c["overdue_day"] for c, s in rec]
        out[site] = {
            "cases": len(cs),
            "recovered": len(rec),
            "recovered_value": sum(c["value_usd"] for c, _ in rec),
            "lost_flagged": sum(1 for s in sts if s["closed"] and s["closed"]["how"] == "lost"),
            "wrong_charges": sum(1 for s in sts if s["closed"] and s["closed"]["how"] == "wrong_charge"),
            "closed_wrongly": sum(1 for s in sts if s["closed"] and s["closed"]["how"] == "closed_wrongly"),
            "open": sum(1 for s in sts if not s["closed"]),
            "open_value": sum(c["value_usd"] for c, s in zip(cs, sts) if not s["closed"]),
            "avg_days_to_recover": round(sum(days) / len(days), 1) if days else None,
            "chases": sum(1 for d in decs if d["final"] in ("remind_worker", "escalate_foreman")),
            "decisions": len(decs),
            "agree": sum(1 for d in decs if d["raw"] == d["label"]),
            "blocked": sum(1 for d in decs if d["blocked"]),
            "critical": sum(1 for d in decs if d["critical"]),
        }
    return out
