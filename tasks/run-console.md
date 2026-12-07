# Run console: a view-only panel over the experience store

## Goal

See the hill-climbing runs without reading JSON by hand: which runs exist, how each climb went, why each proposal was promoted or rejected, and whether the final result is real and specialized. Design first; the build has not started.

Renderings (four screens, sample data): https://claude.ai/artifact/HF7fenoPm4hJtuzHWmqBcW

## Approach

A local, view-only console that reads `experience/` and nothing else. Runs still start and stop in the terminal with `hive`.

Screens:

| Screen | Answers | Reads |
|---|---|---|
| Runs | What exists, what is live, what it cost, whether each suite's margin covers its noise floor | `run_meta.json`, `summary.json`, `generations.jsonl`, `noise.json` |
| One run | How the climb went against the null control and the bar to clear | `generations.jsonl`, `evals/gen-*/report.json`, `trials/*/*/outcome.json` |
| One proposal | What changed, why, and which tasks moved | `overseer/gen-*/`, the candidate diff, both reports, one trial's trace |
| Results | Is the gain above chance, and does each final harness win only on its own suite | `summary.json` per run, `noise.json`, cross-suite held-out reports |

## Decisions

- 2026-12-05: **View only.** The alternative was a console that launches and stops `hive` itself. Rejected for now: a viewer is useful from the first real run and cannot spend money. Start, stop and "measure noise" controls can come later as a second step.
- 2026-12-05: **No data model of its own.** The experience store is the single source; the console derives everything from the files a run already writes.
- 2026-12-05: **Arms are shown in pairs.** The null control sits next to its overseer arm everywhere, because a gain means nothing without it (P9).
- 2026-12-05: **Trials are shaded by reward, not pass/fail.** `python_functions` and `bug_fix` score the fraction of hidden cases passed.
- 2026-12-05: **Overseer spend is labelled an estimate.** It runs on the Claude subscription login, so its `total_cost_usd` is client-side; evaluation spend is the gateway ledger.

## Checked against the code

- The live view needs no change to HIVE. `outcome.json` is written per trial as it finishes (`hive/evaluate.py`, `_run_trial`), `run_meta.json` is written at the start and again in `finally`, and `generations.jsonl` is appended per proposal.
- `_write_json` is a plain `write_text`, not an atomic rename. The console must tolerate a half-written file and retry on the next poll.

## Open questions

- Stack and where it lives in the repo. Not chosen yet.
- The cross-suite matrix on the Results screen needs each final harness scored on the other two suites' held-out splits (phase 5 of [eval-sets-and-first-climb.md](eval-sets-and-first-climb.md)). Where those reports are stored is not defined yet.
- "Export as a report" on the Results screen is in the renderings but is optional for a first build.

## Out of scope

- Starting, stopping or configuring runs from the console.
- Hosting it anywhere but the machine that holds `experience/`.

## Progress log

- 2026-12-05: Renderings made and revised to view-only after the decision above. No code.
