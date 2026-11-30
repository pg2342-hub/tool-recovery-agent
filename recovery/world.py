"""The made-up job sites, tool catalog and checkouts.

Three job sites of one large construction project share a tool crib system. Every checkout has a
due day. Most tools come back on time; the ones that do not become recovery cases. Each case has a
hidden truth (what really happened to the tool) that the generator knows and the agent does not.
The agent only sees what a crib attendant would see: scans, messages, the worker's status and how
long the tool has been out.

Everything here is invented. List prices are stated assumptions (typical retail for the class of
tool), not quotes.
"""

from __future__ import annotations

import random

SITES = ("Site 1", "Site 2", "Site 3")
SITE_NOTE = {
    "Site 1": "process area, main crib",
    "Site 2": "pipe rack and tie-ins, satellite crib",
    "Site 3": "marine offloading, satellite crib",
}

# (item, category, list price USD, safety item: needs calibration or inspection before use)
CATALOG = [
    ("Cordless impact wrench 1/2 in", "power tool", 380, False),
    ("Cordless hammer drill", "power tool", 290, False),
    ("Angle grinder 5 in", "power tool", 210, False),
    ("Band saw, portable", "power tool", 520, False),
    ("Torque wrench 50-250 ft-lb (calibrated)", "calibrated tool", 460, True),
    ("Hydraulic torque wrench kit", "calibrated tool", 6800, True),
    ("Four-gas detector", "safety equipment", 950, True),
    ("Full body harness with lanyard", "safety equipment", 260, True),
    ("Chain fall hoist 2 ton", "rigging", 640, True),
    ("Lever hoist 1.5 ton", "rigging", 330, True),
    ("Rotating laser level", "survey", 1450, False),
    ("Pipe beveling machine", "pipe tool", 3900, False),
    ("Magnetic drill press", "power tool", 1650, False),
    ("Thread gauge set", "inspection", 240, False),
    ("Welding lead and stinger set", "welding", 420, False),
]

# What really happened to an overdue tool, and how often (weights).
TRUTHS = {
    "slow": 40,          # the worker still has it and returns it once reminded
    "returned": 10,      # it came back to the crib but the check-in was missed; a gate read shows it
    "transferred": 15,   # it went to another site with the crew
    "extended": 10,      # the foreman is still using it on a multi-day task
    "rotated_off": 10,   # the worker left the site; the crew has it
    "lost": 15,          # nobody can find it
}

TRANSFER_TEXT = [
    "{crew} took that over to {other} for the tie-ins on day {d}, it is in their gang box",
    "moved it to {other} with the crew, should be in their crib now",
    "that one went to {other} on day {d} when we shifted the crew",
]
EXTEND_TEXT = [
    "still using it on the hydrotest, need it until day {d}",
    "keep it on my crew until day {d}, we are mid-bolt-up on the flange",
    "we need it through day {d} for the night shift, will bring it back after",
]
ROTATED_TEXT = [
    "{worker} rotated off last week, I will check his crew's gang box",
]
FOUND_TEXT = [
    "found it in the conex, will bring it back tomorrow",
    "it was in the truck, dropping it at the crib in the morning",
]
LOST_TEXT = [
    "no idea where that went, looked everywhere",
    "checked the gang boxes and the laydown yard, it is gone",
]


def _rng(*key) -> random.Random:
    return random.Random("|".join(str(k) for k in key))


def make_cases(days: int = 28, per_site_per_day: float = 2.0, seed: int = 7) -> list[dict]:
    """Overdue checkouts that turn into recovery cases over the pilot window."""
    rng = _rng("cases", seed)
    weights = list(TRUTHS.values())
    names = list(TRUTHS.keys())
    cases = []
    n = 0
    for day in range(1, days + 1):
        for site in SITES:
            k = int(per_site_per_day) + (1 if rng.random() < per_site_per_day % 1 else 0)
            k += rng.choice([-1, 0, 0, 1])
            for _ in range(max(0, k)):
                n += 1
                item, cat, price, safety = rng.choice(CATALOG)
                truth = rng.choices(names, weights)[0]
                crew = rng.randint(1, 18)
                others = [s for s in SITES if s != site]
                cases.append({
                    "case_id": f"C-{n:03d}",
                    "site": site,
                    "item": item,
                    "category": cat,
                    "value_usd": price,
                    "safety_item": safety,
                    "worker": f"W-{rng.randint(1000, 1999)}",
                    "crew": f"Crew {crew}",
                    "foreman": f"F-{crew:02d}",
                    "overdue_day": day,            # first day the tool counts as overdue
                    "checkout_day": max(1, day - rng.choice([1, 1, 2, 3, 5])),
                    "truth": truth,
                    "other_site": rng.choice(others),
                    "text_seed": rng.randint(0, 999),
                })
    return cases


def text(pool: list[str], case: dict, **kw) -> str:
    t = pool[case["text_seed"] % len(pool)]
    return t.format(crew=case["crew"], other=case["other_site"], worker=case["worker"], **kw)
