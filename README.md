# tool-recovery-agent

[![tests](https://github.com/pg2342-hub/tool-recovery-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/tool-recovery-agent/actions/workflows/ci.yml)

Demo page: https://pranavgudise.dev/tool-recovery-agent/

On a large construction project, tools leave the crib every shift and some do not come back on time. Today most cribs run an aging list: remind, escalate, and after enough days write the tool off and bill it. That list cannot read the foreman's reply that the crew took the tool to another site, or still needs it for the hydrotest, so it keeps chasing and ends in charge-backs for tools that were never lost.

This build is an agent for that job, plus the dashboard a pilot would be run from:

1. **Agent.** For each overdue checkout, Claude reads what the crib attendant sees (the tool, its value, whether it is a safety item, who has it, scans, transfer requests, messages from the worker or foreman, and what has been done so far) and picks one step: remind the worker, ask the foreman, reconcile a transfer, close as returned, extend the due day, flag as lost, or wait. For chases it drafts the message.
2. **Guardrails.** Hard rules run after the agent: never chase a tool that a crib gate read shows is back, never flag a loss before the foreman has looked, never message a worker who has left the site. A loss is only ever a proposal for the attendant to approve.
3. **Simulated month.** Three job sites, 28 days, 164 overdue tools. Each tool has a hidden truth (still with the worker, returned but not checked in, moved to another site, still in use, worker rotated off, lost). Four setups run on the same tools: a weekly overdue report, daily aging rules, rules on scans (every rule that can be read from structured fields), and the Claude agent.
4. **Gate.** 40 fixed cases (30 from the simulation, 10 written by hand with wording the simulation never uses). The agent must get 36 of 40 right on each of 3 runs with zero critical errors (a charge-back for a tool that is not lost, or a case closed while the tool is still missing).

## Results

| Setup | Gate (3 runs) | Returned or accounted for | Wrong charge-backs | Still open at day 28 |
|---|---|---|---|---|
| Weekly overdue report | n/a | $124,640 | 26 | $60,310 |
| Daily aging rules | 8/40 | $147,720 | 28 | $35,330 |
| Rules on scans | 29/40, 1 critical | $180,320 | 10 | $21,020 |
| Claude agent | 40, 40, 40 of 40, 0 critical | $201,430 | 0 | $17,280 |

The first Claude run scored 36, 35 and 36, so it failed the gate on run 2. Every miss came from two follow-up rules the prompt left unstated (a safety item already with the foreman still gets one worker reminder; the foreman is asked once, then the agent waits). Both rules were written into the prompt and the gate was rerun. Because the fix was found on the gate set, a pilot should add fresh cases from the site's own records before trusting the 40 of 40. The simulated month's replies come from a small set of templates, so its near-perfect agreement is a ceiling, not an estimate.

"Returned or accounted for" counts tools physically returned, transfers reconciled to another site, and due dates extended at the foreman's request (still out, but no longer overdue). Rules on scans get back about the same value physically; the agent's edge is the transfers and extensions it reads from messages and the wrong charge-backs it avoids. The three gate runs and the simulated month cost $2.23 in API calls (266 calls, under a cent each).

## Run it

Python 3.10+, standard library only (the `anthropic` package is needed only to refresh the Claude runs).

```
python3 -m eval.run_eval        # gate + simulated month for every setup, writes eval/results/results.json
python3 -m unittest             # tests
python3 scripts/build_demo.py   # rebuild docs/index.html
```

Claude's answers are recorded in `data/claude/` (model `claude-opus-5-5`, structured JSON output, effort low). The `claude runs` GitHub Action refreshes them with `python3 -m eval.run_eval --live`.

## Layout

```
recovery/world.py      sites, tool catalog, overdue checkouts and their hidden truths
recovery/sim.py        the month: reviews, what each step leads to, per-site results
recovery/policy.py     the labelled next step, the aging-rule baseline, guardrails, critical errors
recovery/baselines.py  aging rules, rules on scans, reference
recovery/agent.py      the Claude agent (prompt, schema, recorded answers, cost)
eval/build_cases.py    builds the 40-case gate set (eval/cases.json)
eval/run_eval.py       gate + simulation for every setup
scripts/build_demo.py  the demo page
```

## Data

Everything is made up: sites, crews, workers, tools, checkouts, scans and messages. Tool prices are typical list prices for each class of tool, stated as assumptions. What really happened to each tool is drawn by the generator and never shown to any setup. Nothing here comes from any company's systems.
