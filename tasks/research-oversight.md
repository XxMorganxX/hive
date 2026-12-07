# Research oversight: runs, loop changes and data tracking

## Goal

Watch the real HIVE experiments as they run, for proposal weeks 2–3 (baseline Pi, team designs), 6–7 (first experiments, failure modes, refinement) and 8 (baseline vs fixed teams vs self-improving). Three jobs:

1. Keep a record of every change to the loop's architecture and infrastructure, and why it was made.
2. Make sure every run records enough to review any generation of any harness after the fact.
3. Log findings in plain words, so the final report can be written from this file and the run store.

Related logs: [eval-sets-and-first-climb.md](eval-sets-and-first-climb.md) (suites, noise, climb), [pi-team-topologies.md](pi-team-topologies.md) (Pi teams), [run-console.md](run-console.md) (the admin console, built in a separate session).

## How runs are executed

- Runs execute from a clean git worktree, `../hive-runs`, checked out at a fixed commit, never from the main working tree. Another session edits the main tree at the same time. A run from a tree that changes mid-run can't be reproduced.
- `--output-dir` points at this repo's `experience/`, so the console sees every run.
- The key comes from the gitignored `.env`: `set -a; . ./.env; set +a`. HIVE doesn't read `.env` itself.
- Logs of the `hive` commands themselves go to `experience/_logs/`.

## Data contract with the console session

Agreed 2026-12-07 with the console session (`hive console`, [run-console.md](run-console.md)):

- These stay stable: the `proposal.json` keys {rationale, cost_usd, error}; the trial `outcome.json` keys {task_id, trial, status, reward, error_class, detail, usage.cost_usd, trial_dir}; the generation-row keys {generation, scope, status, child_id, child_selection_score, incumbent_score_before, promoted, reason, rationale, overseer_cost_usd, eval_cost_usd, citations}; and the config-snapshot keys {overseer_kind, scopes, generations, promotion_margin, max_usd, trials_per_task, model, suite_name, execution_backend, agent_settings}.
- Additions are new keys or files only, announced to the console session before merge.
- Planned addition: `run_meta.json` gains `process` {pid, hostname}, so the console can tell a killed run from a live one.
- Cross-suite held-out reports: `experience/<experiment>/<run-id>/crosssuite/<suite>/report.json` plus `execution.json`, written by a `hive eval --candidate <final> --suite <name>` mode. Decided by Morgan 2026-12-07 (relayed by the console session).
- The console is on branch `run-console` (79d6d10, unpushed). It touches hive/cli.py and hive/noise.py, so loop work based on main will need a merge there.

## Loop and infrastructure change log

Every change to the controller, loop, graders, sandbox, gateway or recorded data, with its reason.

| Date | Change | Why | Commit |
|---|---|---|---|
| 2026-12-07 | `run_meta.json` gains `process` {pid, hostname} | The console can tell a killed run from a live one (a SIGKILL never reaches the finally block) | b2b84f1 (branch run-data-tracking) |
| 2026-12-07 | Baseline before this work: commit 8f2ba84 (three 50-task suites, shared graders, `hive noise`) | Starting point | 8f2ba84 |

## Findings (plain words, for the report)

- 2026-12-07: **The isolation setup works end to end on a real model.** The first real containerized trial ran: container, then the gateway, then OpenAI. The gateway recorded the provider's error and classed it `quota`. All 6 trials errored because the OpenAI account has no active billing. No money was spent, and the failure was classified correctly rather than scored as a wrong answer (P8). Run: `experience/pi-exact-answer/eval-20261207-221640`.

## Progress log

- 2026-12-07: Run worktree created at 8f2ba84. Smoke eval on `exact_answer` ran: infrastructure OK, OpenAI billing inactive, so it's blocked on Morgan. Contacted the console session and agreed on the data contract above. Started a design workflow for Pi team topologies and an audit of what the loop records.

- 2026-12-07: Billing fixed. The smoke eval re-ran: Pi seed 5/6 on `exact_answer` search (k = 1), $0.0012, docker isolated (`eval-20261207-222719`). Calibration started on all three climb suites' search splits (k = 3, concurrency 4 each, run in parallel).

## Decisions (Morgan, 2026-12-07)

- **Runs on the laptop, kept awake with `caffeinate`,** not the Hub. The images and the console are here, and moving would cost about an hour of setup. The rule that long jobs go to the Hub is waived for these runs.
- **Total OpenAI cap: $20** across calibration, noise, climbs and team baselines. The overseer runs on the Claude subscription, and its dollar figures are client-side estimates that don't count against this cap. Each experiment's `[loop] max_usd` mixes both, so it is not the ledger for this cap. The ledger is the sum of trial `usage.cost_usd`, tracked below.
- **The findings report for the final write-up is Markdown in the repo,** at `docs/findings.md`.

## OpenAI spend ledger (cap $20)

| Date | Run | Spend |
|---|---|---|
| 2026-12-07 | smoke `pi-exact-answer` eval ×2 | $0.0012 |

## Open questions

- None open.
