"""Build docs/index.html from eval/results/results.json, then add the shared chrome.

    python3 scripts/build_demo.py
"""

from __future__ import annotations

import html
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "tool-recovery-agent"
CSS = open(os.path.join(ROOT, "scripts", "_starter_css.txt")).read()

SETUPS = [
    ("weekly_report", "Weekly overdue report", "Today's habit: an aging list once a week; remind, escalate, then charge at 10 days"),
    ("daily_rules", "Daily aging rules", "The same aging rules, run every review day"),
    ("scan_rules", "Rules on scans", "Every crib rule that reads scans, transfer requests and worker status; ignores messages"),
    ("claude", "Claude agent", "Claude reads the whole case, messages included, inside the same guardrails"),
]
ACTION_NAMES = {"remind_worker": "Remind worker", "escalate_foreman": "Ask foreman",
                "reconcile_transfer": "Reconcile transfer", "close_returned": "Close, returned",
                "extend_due": "Extend due day", "flag_lost": "Flag as lost", "wait": "Wait"}
E = html.escape


def usd(n) -> str:
    return f"${n:,.0f}"


def chart(sims: dict) -> str:
    """Open overdue value per day, one line per setup, drawn to scale."""
    W, H, L, R, T, B = 760, 300, 64, 150, 16, 34
    names = [k for k, *_ in SETUPS if k in sims and sims[k].get("series")]
    top = max(p["open_value"] for k in names for p in sims[k]["series"]) or 1
    step = 50000
    ymax = ((top // step) + 1) * step
    days = len(sims[names[0]]["series"])

    def x(d):
        return L + (d - 1) / (days - 1) * (W - L - R)

    def y(v):
        return T + (1 - v / ymax) * (H - T - B)

    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="chart-t" class="chart">'
             '<title id="chart-t">Value of tools overdue and unresolved, by day, for each setup</title>']
    for v in range(0, ymax + 1, step):
        parts.append(f'<line x1="{L}" x2="{W-R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                     f'<text x="{L-8}" y="{y(v)+4:.1f}" text-anchor="end" class="ax">${v//1000}k</text>')
    for d in (1, 7, 14, 21, 28):
        parts.append(f'<text x="{x(d):.1f}" y="{H-12}" text-anchor="middle" class="ax">Day {d}</text>')
    styles = {"weekly_report": "w", "daily_rules": "d", "scan_rules": "s", "claude": "c"}
    labels = dict((k, n) for k, n, _ in SETUPS)
    ends = []
    for k in names:
        pts = " ".join(f"{x(p['day']):.1f},{y(p['open_value']):.1f}" for p in sims[k]["series"])
        parts.append(f'<polyline points="{pts}" class="ln {styles[k]}" data-setup="{k}"/>')
        last = sims[k]["series"][-1]["open_value"]
        ends.append([y(last), k, last])
    ends.sort()
    for i in range(1, len(ends)):  # keep end labels apart
        if ends[i][0] - ends[i - 1][0] < 26:
            ends[i][0] = ends[i - 1][0] + 26
    for yy, k, last in ends:
        parts.append(f'<text x="{W-R+10}" y="{yy:.1f}" class="lab {styles[k]}" data-setup="{k}">'
                     f'<tspan x="{W-R+10}">{E(labels[k])}</tspan><tspan x="{W-R+10}" dy="13" class="ax">'
                     f'{usd(last)} open</tspan></text>')
    parts.append("</svg>")
    return "".join(parts)


def stat(label, value, sub="") -> str:
    return f'<div class="st"><span>{E(label)}</span><b>{value}</b>{f"<i>{E(sub)}</i>" if sub else ""}</div>'


def board(sims: dict) -> str:
    out = []
    for k, name, desc in SETUPS:
        s = sims.get(k)
        hidden = "" if k == "claude" else " hidden"
        if not s:
            continue
        missing = s.get("missing_answers", 0)
        a = s["summary"]["All"]
        body = [f'<div class="spanel" data-panel="{k}"{hidden}>', f'<p class="pdesc">{E(desc)}.</p>']
        if missing:
            body.append(f'<p class="pend">Claude answers not recorded yet for {missing} reviews; '
                        'run the <span class="n">claude runs</span> Action to fill them.</p>')
        body.append('<div class="sum">' + "".join([
            stat("Returned or accounted for", usd(a["recovered_value"]), f'{a["recovered"]} of {a["cases"]} tools, incl. transfers and extensions'),
            stat("Still open on day 28", usd(a["open_value"]), f'{a["open"]} tools'),
            stat("Wrong charge-backs", str(a["wrong_charges"]), "tools flagged lost that were not"),
            stat("Days to resolve", str(a["avg_days_to_recover"] if a["avg_days_to_recover"] is not None else "n/a"), "average, resolved tools"),
            stat("Chases sent", str(a["chases"]), "reminders and foreman asks"),
        ]) + "</div>")
        body.append('<div class="tiles">')
        for site in ("Site 1", "Site 2", "Site 3"):
            t = s["summary"][site]
            body.append(
                f'<div class="tile"><h3>{site}</h3><dl>'
                f'<dt>Overdue tools</dt><dd>{t["cases"]}</dd>'
                f'<dt>Returned or accounted for</dt><dd>{usd(t["recovered_value"])}</dd>'
                f'<dt>Open, day 28</dt><dd>{usd(t["open_value"])}</dd>'
                f'<dt>Wrong charge-backs</dt><dd>{t["wrong_charges"]}</dd>'
                f'<dt>Agreed with the label</dt><dd>{t["agree"]} of {t["decisions"]}</dd>'
                f'<dt>Blocked by guardrails</dt><dd>{t["blocked"]}</dd></dl></div>')
        body.append("</div></div>")
        out.append("".join(body))
    return "".join(out)


def verdict(res: dict) -> str:
    g = res["gate"]
    rows = []
    entries = [("aging_rules", "Aging rules", "Days overdue only", res["setups"]["aging_rules"]["runs"][0], None),
               ("scan_rules", "Rules on scans", "Ignores messages", res["setups"]["scan_rules"]["runs"][0], None)]
    for i, r in enumerate(res["setups"]["claude"]["runs"], 1):
        entries.append(("claude", f"Claude, run {i}", "Same prompt, same cases", r, i))
    for key, name, sub, r, run in entries:
        cells = []
        for row in r["rows"]:
            cls = "crit" if row["critical"] else ("pass" if row["pass"] else "fail")
            word = "passed" if row["pass"] else ("failed with a critical error" if row["critical"] else "failed")
            cells.append(f'<a class="cell {cls}" href="#case-{row["id"]}" data-case="{row["id"]}" '
                         f'aria-label="{E(name)} case {row["id"]} {word}"></a>')
        missing = key == "claude" and res["setups"]["claude"].get("missing_answers")
        if key == "claude":
            go = res["setups"]["claude"]["go"]
        else:
            go = res["setups"][key]["go"]
        badge = ('<span class="gate pend">PENDING</span>' if missing else
                 f'<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span>')
        rows.append(f'<div class="vrow"><div class="vwho"><b>{E(name)}</b><span>{E(sub)}</span></div>'
                    f'<div class="strip" role="group" aria-label="{E(name)}: every case">{"".join(cells)}</div>'
                    f'<div class="vscore"><b>{r["passed"]}</b><span>of {r["total"]} right<br>'
                    f'{r["critical"]} critical</span></div>{badge}</div>')
    return (f'<section class="verdict" id="eval" aria-labelledby="verdict-h"><div class="vhead">'
            f'<h2 id="verdict-h">Same {g["of"]} cases, same gate</h2><p>Pass mark: <b>at least {g["min_pass"]} of {g["of"]} '
            f'on each of {g["runs"]} runs, zero critical errors</b></p></div>{"".join(rows)}'
            '<div class="legend"><span><i class="pass"></i>Right step</span><span><i class="fail"></i>Wrong step'
            '</span><span><i class="crit"></i>Critical: a charge-back for a tool that is not lost, or a case '
            'closed while the tool is missing</span></div></section>')


def case_table(res: dict) -> str:
    claude = res["setups"]["claude"]["runs"][0]["rows"]
    scan = res["setups"]["scan_rules"]["runs"][0]["rows"]
    out = []
    for c, cr, sr in zip(res["cases"], claude, scan):
        v = c["view"]
        bits = [f'{E(v["item"])}, {usd(v["value_usd"])}{", safety item" if v["safety_item"] else ""}',
                f'{v["days_overdue"]} day{"" if v["days_overdue"] == 1 else "s"} overdue, '
                f'{v["reminders_sent"]} reminder{"" if v["reminders_sent"] == 1 else "s"}, '
                f'{"foreman asked day " + str(v["foreman_escalated_day"]) if v["foreman_escalated_day"] else "foreman not asked"}'
                f'{", worker rotated off" if v["worker_status"] == "rotated_off" else ""}']
        for s in v["scans"]:
            bits.append(f'Scan day {s["day"]}: {E(s["where"])}')
        if v.get("transfer_request"):
            bits.append(f'Transfer request to {E(v["transfer_request"]["to"])}')
        for m in v["messages"]:
            bits.append(f'{E(m["from"].capitalize())}, day {m["day"]}: “{E(m["text"])}”')
        tier = c["source"].split("-")[0]

        def verdict_cell(r):
            if r["pass"]:
                return f'<td class="v ok">{E(ACTION_NAMES.get(r["action"], r["action"]))}</td>'
            crit = " crit" if r["critical"] else ""
            return (f'<td class="v bad{crit}">{E(ACTION_NAMES.get(r["action"], r["action"]))}'
                    + (f'<div class="why">{E(r["critical"])}</div>' if r["critical"] else "") + "</td>")
        note = f'<div class="ch">{E(c["note"])}</div>' if c["note"] else ""
        out.append(f'<tr id="case-{c["id"]}" data-tier="{tier}"><td class="n">{c["id"]}</td>'
                   f'<td class="tx">{"<br>".join(bits)}{note}</td>'
                   f'<td>{E(ACTION_NAMES[c["label"]])}</td>{verdict_cell(sr)}{verdict_cell(cr)}</tr>')
    n_sim = sum(1 for c in res["cases"] if c["source"] == "simulation")
    n_hand = len(res["cases"]) - n_sim
    return ('<div class="seg" role="radiogroup" aria-label="Filter cases">'
            f'<button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp; <span>{len(res["cases"])}</span></button>'
            f'<button type="button" role="radio" aria-checked="false" data-t="simulation">From the simulation&nbsp; <span>{n_sim}</span></button>'
            f'<button type="button" role="radio" aria-checked="false" data-t="hand">Written by hand&nbsp; <span>{n_hand}</span></button></div>'
            '<div class="scroll"><table class="t" id="cases"><thead><tr><th>#</th><th>What the attendant sees</th>'
            '<th>Right step</th><th>Rules on scans</th><th>Claude, run 1</th></tr></thead><tbody>'
            + "".join(out) + "</tbody></table></div>")


def examples(res: dict) -> str:
    ex = res["simulation"].get("claude", {}).get("examples") or []
    ex = [e for e in ex if e["reason"] != "no recorded answer"]
    if not ex:
        return '<p class="note">The agent\'s drafted messages appear here once the Claude runs are recorded.</p>'
    rows = []
    for e in ex:
        msg = f'<div class="msg">{E(e["message"])}</div>' if e["message"] else ""
        rows.append(f'<tr><td class="n">{E(e["case_id"])}<div class="ch">{E(e["site"])}, day {e["day"]}</div></td>'
                    f'<td class="tx">{E(e["item"])}</td><td><span class="tag">{E(ACTION_NAMES[e["action"]])}</span>'
                    f'<div class="why">{E(e["reason"])}</div>{msg}</td></tr>')
    return ('<div class="scroll"><table class="t"><thead><tr><th>Case</th><th>Tool</th><th>Step, reason and '
            'drafted message</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def build() -> str:
    res = json.load(open(os.path.join(ROOT, "eval", "results", "results.json")))
    sims = res["simulation"]
    cost = res["cost"]
    claude_sum = sims["claude"]["summary"]["All"]
    recorded = not sims["claude"].get("missing_answers")
    if recorded:
        desc = (f"Over a simulated month at three job sites, the Claude agent returned or accounted for "
                f"{usd(claude_sum['recovered_value'])} of overdue tools with {claude_sum['wrong_charges']} wrong charge-backs.")
    else:
        desc = "An agent that recovers overdue tools across job sites: chases, reconciles transfers, flags losses for approval."
    seg = "".join(f'<button type="button" role="radio" aria-checked="{"true" if k == "claude" else "false"}" '
                  f'data-s="{k}">{E(n)}</button>' for k, n, _ in SETUPS if k in sims)
    cost_line = (f'{cost["calls"]} recorded Claude calls, {"$" + format(cost["usd_total"], ".2f")} in all '
                 f'(about ${cost["usd_per_call"]:.3f} and {cost["median_seconds"]} s per case review).'
                 if cost["calls"] else "No Claude calls recorded yet.")
    n = sims["claude"]["summary"]["All"]["cases"]
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tool recovery agent</title>
<meta name="description" content="{E(desc)}">
{CSS}
.result{{margin:36px 0 0;border:1px solid var(--rule);border-radius:16px;background:#fbfaf6;padding:20px 24px 24px}}
.result .seg{{margin:0 0 14px}}
@media (max-width:560px){{.result .seg{{border-radius:14px;display:grid;grid-template-columns:1fr 1fr;gap:4px}}.result .seg button{{text-align:center}}}}
.rhead{{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:6px 24px;margin:0 0 14px}}
.rhead h2{{all:unset;font:400 22px/1.2 var(--serif)}}
.rhead p{{margin:0;color:var(--ink-2);font-size:15px}}
.pdesc{{margin:0 0 16px;color:var(--ink-2);font-size:15px}}
.pend{{margin:0 0 14px;font-size:14px;border:1px dashed var(--ink-2);border-radius:12px;padding:10px 14px}}
.sum{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;padding:0 0 18px;border-bottom:1px solid var(--rule)}}
.st span{{display:block;font-size:13px;color:var(--ink-2)}}
.st b{{display:block;font:400 30px/1.15 var(--serif);font-variant-numeric:tabular-nums;margin-top:4px}}
.st i{{display:block;font-style:normal;font-size:12px;color:var(--ink-2);margin-top:2px}}
.tiles{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:18px}}
.tile{{border:1px solid var(--rule);border-radius:12px;padding:14px 16px;background:var(--paper)}}
.tile h3{{margin:0 0 8px;font:400 20px/1.2 var(--serif)}}
.tile dl{{display:grid;grid-template-columns:1fr auto;gap:4px 12px;margin:0;font-size:14px}}
.tile dt{{color:var(--ink-2)}}.tile dd{{margin:0;text-align:right;font-variant-numeric:tabular-nums}}
.gate.pend{{background:transparent;color:var(--ink);border:1.5px dashed var(--ink)}}
.strip{{grid-template-columns:repeat(40,minmax(0,1fr));gap:3px}}
.chart{{width:100%;height:auto;display:block}}
.chart .grid{{stroke:var(--rule-soft);stroke-width:1}}
.chart .ax{{font:400 11px var(--sans);fill:var(--ink-2);font-variant-numeric:tabular-nums}}
.chart .lab{{font:500 12px var(--sans);fill:var(--ink)}}
.chart .ln{{fill:none;stroke-width:2;stroke-linejoin:round}}
.chart .ln.w{{stroke:var(--ink);stroke-dasharray:2 4}}
.chart .ln.d{{stroke:var(--ink-2);stroke-dasharray:7 4}}
.chart .ln.s{{stroke:var(--ink)}}
.chart .ln.c{{stroke:var(--green);stroke-width:3}}
.chart .lab.c{{fill:var(--green-deep)}}
.chart [data-setup].dim{{opacity:.25}}
.msg{{margin-top:6px;padding:8px 10px;border-left:0;border:1px solid var(--rule);border-radius:8px;background:var(--paper);font-size:14px;max-width:34em}}
@media (max-width:1000px){{.sum{{grid-template-columns:repeat(2,minmax(0,1fr))}}.tiles{{grid-template-columns:1fr}}}}
@media (max-width:640px){{.result{{padding:16px}}.strip{{gap:2px}}}}
</style></head><body><main>
<div class="head">
<h1>Tool recovery agent</h1>
<p class="lead">On a large project, tools leave the crib every shift and some do not come back on time. This agent reviews each overdue checkout, decides the next step (remind the worker, ask the foreman, reconcile a transfer to another site, extend the due day, or send it for approval as lost) and drafts the message. Hard rules sit around it, and a person approves every loss.</p>
</div>
<section class="result" aria-labelledby="res-h">
<div class="rhead"><h2 id="res-h">Four weeks at three job sites</h2><p>The same {n} overdue tools under each setup. Pick one.</p></div>
<div class="seg" role="radiogroup" aria-label="Setup">{seg}</div>
{board(sims)}
</section>
<div class="layout"><div class="content">
<h2 id="month">Value still unresolved, day by day</h2>
<p class="point">Every setup sees the same {sims["claude"]["summary"]["All"]["cases"]} overdue tools over 28 days. The line is the list value of tools that are overdue and not yet resolved. A wrong charge-back resolves a case on paper, so it shows up in the board above, not as a drop here.</p>
<figure>{chart(sims)}</figure>
<h2 id="evalh">The gate</h2>
<p class="point">Before a pilot, the agent has to pick the right step on 40 fixed cases: 30 taken from the simulation and 10 written by hand with wording the simulation never uses. Select a square to read the case.</p>
{verdict(res)}
<p class="point">The first Claude run scored 36, 35 and 36, so it failed the gate on run 2. Every miss came from two follow-up rules the prompt left unstated: a safety item already with the foreman still gets one worker reminder, and the foreman is asked once before the agent waits. Both rules went into the prompt and the gate was rerun. Since that fix was found on these cases, a pilot adds fresh cases from the site's own records first. The simulated month's replies come from a small set of templates, so its near-perfect agreement is a ceiling, not an estimate; the 10 hand-written cases and the site's own records are the real test.</p>
<h2 id="sent">What the agent decided and wrote</h2>
<p class="point">One example of each step from the simulated month, with Claude's reason and the message it drafted.</p>
{examples(res)}
<h2 id="detail">Every case</h2>
{case_table(res)}
<h2 id="how">How it works</h2>
<p class="point"><b>What the agent sees:</b> the tool, its value and whether it is a safety item, who has it, scans (crib gate reads, scans at other sites' cribs, laydown yards), transfer requests, messages from the worker or foreman, and what has been done so far. Never the hidden truth.</p>
<p class="point"><b>Guardrails after the agent:</b> never chase a tool that a crib gate read shows is back; never flag a loss before the foreman has looked; never message a worker who has left the site. A loss is only ever a proposal for the crib attendant.</p>
<p class="point"><b>Why messages matter:</b> rules on scans alone miss a foreman saying the crew took a tool to another site or still needs it, so they keep chasing and end in charge-backs. Reading those messages is the agent's job.</p>
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#res-h">Four weeks, by setup</a><a href="#month">Day by day</a><a href="#evalh">The gate</a><a href="#sent">What it wrote</a><a href="#detail">Every case</a><a href="#how">How it works</a></nav>
<div><h3>Data</h3><p>Everything is synthetic: sites, crews, workers, tools, checkouts, scans and messages. Tool prices are typical list prices for the class of tool, stated as assumptions. What really happened to each tool is drawn by the generator and hidden from every setup. {E(cost_line)}</p></div>
<div><h3>Run it yourself</h3><p>Python 3.10+, standard library only. Claude answers are recorded in data/claude.</p><pre>python3 -m eval.run_eval
python3 -m unittest
python3 scripts/build_demo.py</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div>
</main>
<script>
const segs=[...document.querySelectorAll('.result .seg button')];
function pick(s){{
 segs.forEach(b=>b.setAttribute('aria-checked',String(b.dataset.s===s)));
 document.querySelectorAll('.spanel').forEach(p=>p.hidden=p.dataset.panel!==s);
 document.querySelectorAll('.chart [data-setup]').forEach(e=>e.classList.toggle('dim',e.dataset.setup!==s));
}}
segs.forEach(b=>b.addEventListener('click',()=>pick(b.dataset.s)));
pick('claude');
const fs=[...document.querySelectorAll('.content .seg button')];
fs.forEach(b=>b.addEventListener('click',()=>{{
 fs.forEach(x=>x.setAttribute('aria-checked',String(x===b)));
 const t=b.dataset.t;document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(t==='all'||r.dataset.tier===t));
}}));
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{{
 document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));
 fs.forEach(x=>x.setAttribute('aria-checked',String(x.dataset.t==='all')));
 document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=false);
 const row=document.getElementById('case-'+c.dataset.case); row&&row.classList.add('lit');
}}));
</script></body></html>
"""
    return page


if __name__ == "__main__":
    out = os.path.join(ROOT, "docs", "index.html")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(build())
    open(os.path.join(ROOT, "docs", ".nojekyll"), "w").close()
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "demo_chrome.py"), out, "--repo", REPO], check=True)
    print("wrote", out)
