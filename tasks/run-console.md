# Run console: a view-only panel over the experience store

## Goal

See the hill-climbing runs without reading JSON by hand: which runs exist, how each climb went, why each proposal was promoted or rejected, and whether the final result is real and specialized. The One run screen ("the climb") is the first one built; the other three are still renderings only.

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
- 2026-12-07: **Stack: `hive console` on the standard library.** Morgan's choice over a separate Vite/React app (a second toolchain and a build step) and a static HTML generator (can't show a live run). Keeps HIVE dependency-free and testable with pytest.
- 2026-12-07: **Null partner auto-matched, switchable.** Morgan's choice over "newest `<name>-null` run" (can silently pair runs measured under other settings) and "pick by hand". Match rule and tie-break in the spec below.
- 2026-12-07: **One run screen first, reached from a plain run list.** The Runs screen isn't built, so `/` is a bare picker. My call: the climb needs an entry point, and the picker is a few lines.
- 2026-12-07: **No web fonts.** My call: the console makes no network requests at all, so it uses the system UI and monospace stacks in place of the rendering's Google fonts.
- 2026-12-07: **Null arm plotted as re-measured score, not its incumbent.** My call, matching the rendering: each null generation re-scores the same harness, so that line is the spread chance alone gives. A null child that got promoted is marked, because that is a promotion by chance and the most important thing the null arm can show.
- 2026-12-07: **Cross-suite held-out reports live at `experience/<experiment>/<run-id>/crosssuite/<other-suite>/report.json`.** Morgan's decision, on the run session's proposal: one run's evidence stays in its own directory. Written by a `hive eval --candidate <final> --suite <name>` mode (run session's side); the Results screen's cross-suite matrix reads it.
- 2026-12-05: **Overseer spend is labelled an estimate.** It runs on the Claude subscription login, so its `total_cost_usd` is client-side; evaluation spend is the gateway ledger.

## Checked against the code

- The live view needs no change to HIVE. `outcome.json` is written per trial as it finishes (`hive/evaluate.py`, `_run_trial`), `run_meta.json` is written at the start and again in `finally`, and `generations.jsonl` is appended per proposal.
- `_write_json` is a plain `write_text`, not an atomic rename. The console must tolerate a half-written file and retry on the next poll.
- `run_meta.json`'s `spent_usd` is 0 until the run ends (it is written again only in `finally`), and `generations.jsonl` gets a generation's rows only when the whole generation ends. Live spend and live progress have to be derived from the in-flight files: `overseer/gen-NNN/proposal.json` (written when a proposal returns, with `cost_usd`) and each trial's `outcome.json` (`usage.cost_usd`).
- A process killed with SIGKILL leaves `ended_at: null` forever, so "running" can't be read from `run_meta.json` alone.
- The dry-run noise records under `experience/` are schema 1, which `hive run` no longer matches; the console uses the same matching rule, so those runs show "no matching noise record".

## Spec: the One run screen (2026-12-07)

Built first because it answers the question the first real climb raises: did the overseer arm beat the bar, and by more than its null control did by chance?

**Shape.** `hive console [--experience DIR] [--host H] [--port N]` serves a local page from Python's `http.server`; no new dependencies. `/` lists runs (a plain picker, not the Runs screen), `/runs/<experiment>/<run id>` is the climb, and `/api/...` serves the JSON both pages render. The page is vanilla JS with an inline SVG chart and polls while the run is live. Code lives in `hive/console/`: one module builds the climb view from a run directory (pure, tested), one finds null partners, one serves. Tunables (poll interval, staleness threshold, default port) live in `hive/console/settings.py`; the page reads the poll interval from the API, so there is one copy.

**What it shows** (the rendering's layout, minus its decorative nav):

- Header: experiment, run id, state, start time and age, run directory.
- Settings strip: model, agent, search split size × trials, margin, where trials ran, code commit and whether it was dirty.
- Climb chart: the opened run's incumbent as a step line, every evaluated child as a dot (filled when promoted, hollow when rejected), the bar band (incumbent to incumbent + margin) over each incumbent segment, an in-flight child as a dashed dot at its mean so far, and the null partner's re-measured score per generation as a dashed line, with a filled dot where a null child was promoted by chance. Children that were never scored (unjustified, invalid, unchanged, duplicate, over budget) are marked on the axis so the chart never looks like a generation was skipped. With scopes, a generation's children sit side by side.
- Budget: spent of cap, split into overseer and evaluation; overseer spend labelled as the overseer's own report.
- This evaluation: the live (or latest) evaluation as a task × trial grid shaded by reward, errored and waiting cells distinct, with counts and the mean so far.
- Noise floor: the newest matching record (same suite, search split, model, trials per task, which is `hive run`'s rule), with sd, MDE, the suggested margin, flipping tasks, and whether this run's margin covers it; notes when the record measured another seed or backend.
- Proposals table: newest first, one row per proposal plus the in-flight generation and the seed. Each row expands to the full rationale, the selection reason, the citations and the run-relative record paths.

**Run state**, derived in this order: `run_meta.error` set → failed; `summary.json` present → completed or stopped on budget; `ended_at` set → ended without a summary; else running, unless no file in the run has changed for `STALE_AFTER_S`, then "no activity for N min" (the process may have been killed). The live phase is read from the newest generation without a row: overseer record without `proposal.json` → proposing; eval dir without `report.json` → evaluating; report present but no row → deciding; all rows in and no summary → held-out scoring.

**Null partner.** For an overseer run, the candidates are the runs under `<experiment>-null/` with the same seed id, suite, model and trials per task; the default is the one whose start time is closest. The page offers the others in a dropdown, and says plainly when there is no match. A null run opened on its own shows its own climb and links to its overseer arm's runs; it gets no partner line.

**Safety.** Only names that are one path segment of letters, digits, `.`, `_` or `-` are accepted, and every path is checked to resolve inside the experience directory. The server binds to 127.0.0.1 by default and never writes.

## Open questions

- Once run_meta.json records the run's process, replace the 30-minute "stalled" heuristic with a liveness check (same host only).
- "Export as a report" on the Results screen is in the renderings but is optional for a first build.

## Out of scope

- Starting, stopping or configuring runs from the console.
- Hosting it anywhere but the machine that holds `experience/`.

## Progress log

- 2026-12-05: Renderings made and revised to view-only after the decision above. No code.
- 2026-12-07: Stack and pairing decided; spec for the One run screen written above. Building it.
- 2026-12-07: **One run screen built.** `hive/console/` (store, pairing, climb, runs, server, settings, static page), `hive console` in `hive/cli.py`, and `hive/noise.py` gained `find_noise_record_in` (plain-settings lookup; `find_noise_record` delegates to it, behaviour unchanged). Tests: `tests/test_console.py` (52) on fixture runs from `tests/console_fixtures.py`, including every live phase, half-written files and a real dry run from `hive run`. Full suite 2432 passed (Docker tests deselected).
  - Checked in Chrome against a generated live climb (bug_fix, 30 tasks × 3, generation 5 mid-evaluation, null partner, noise record): chart, bands, null line, budget, trial grid, noise verdict, expandable proposal rows, null picker and the null-arm page all render. No console errors. Adding outcome files moved the live count (54 → 63 of 90) and the spend on the next read. A foreign Host header gets a 403.
  - Fixes from that pass: `replaceChildren` wrote a null as the text "null" (the render list is now filtered); at phone width the chart shrank past legibility, so it keeps a 600 px minimum and scrolls inside its panel.
  - The page sets a CSP (`default-src 'self'`) and builds every node with text nodes, so overseer rationales can't inject markup.
- 2026-12-07: Coordinated with the session running the real experiments (it owns hive/agents/pi and the loop). It agreed to keep the paths and fields the console reads stable, will add `"process": {pid, hostname, ...}` to run_meta.json so the console can tell a killed run from a quiet one, and proposed `experience/<experiment>/<run-id>/crosssuite/<other-suite>/report.json` for cross-suite held-out reports (logged under Open questions; Morgan's call).
