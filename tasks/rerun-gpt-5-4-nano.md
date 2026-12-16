# Re-run the climbs on gpt-5.4-nano

## Goal

OpenAI retired `gpt-5-nano`, the trial model for every experiment in [findings.md](../docs/findings.md). Every call now returns 404 `model_not_found` ("has been deprecated"), so no suite can be run. Move the three climb suites to a served model and re-run the noise floors and the climbs (overseer and null arm per suite), so the harness can be run again and `python_functions` gets the climb it never had.

## Approach

Outcome: stopped before any climb; see the last progress entries. The plan as first written:

1. Probe candidate models with one trial per task on each suite's search split.
2. Switch every Pi arm of the three suites to the chosen model (climb, null and fixed team arms stay equal, as `tests/test_experiments.py` requires).
3. `hive noise --runs 5` per suite at k = 5; set each `promotion_margin` from its record.
4. Climb: 5 generations, overseer and null arm per suite, same run id.
5. Results under `experience/gpt-5.4-nano/`, apart from the gpt-5-nano results.

## Decisions

- 2026-12-16: **gpt-5.4-nano at `thinking = "low"`** (chosen by Morgan over two alternatives: keep the gpt-5-nano results and document the retirement, or add a "no reasoning" level to config, gateway and adapters). It needs no code change. Known cost: the suites were rewritten to be hard for gpt-5-nano, and on gpt-5.4-nano they sit far above the 30–70% band (P14), so there is little headroom and a null climb is the likely result. These results are not comparable with the gpt-5-nano findings.
- 2026-12-16: `bug_fix` goes back to 5 generations; the 3-generation cut was for the $20 cap, which Morgan has raised.
- 2026-12-16: Team arm configs move to gpt-5.4-nano too, so every arm of a suite shares one model. The team comparison is not re-run here.

## Progress log

- 2026-12-16: A `python_functions` climb launched on gpt-5-nano errored on every trial (404, model retired); stopped after 3 minutes at $0, leftover containers and networks removed. Partial run dirs: `experience/pi-python-functions{,-null}/20261216-162730` (ignore).
- 2026-12-16: Probes, 1 trial per task, 30 search tasks, Pi seed (observed):
  - gpt-5.4-nano, low: python_functions 0.93, bug_fix 0.95, workspace_questions 0.80; about $0.12–0.15 a suite.
  - gpt-5.4-nano, minimal: 400 from OpenAI ("'minimal' is not supported"; it takes none, low, medium, high, xhigh). HIVE allows only minimal/low/medium/high.
  - gpt-4.1-mini: 400 ("reasoning.effort is not supported"); Pi always sends an effort.
  - Models the key reaches (2026-12-16): gpt-4.1, gpt-4.1-mini, gpt-5.1, 5.2, 5.4 (+mini, nano), 5.5, 5.6 variants.
- 2026-12-16: Branch `rerun-gpt-5.4-nano` from `integration` (e9ef452) in the `hive-runs` worktree. Code is identical to the commit the gpt-5-nano climbs ran on (4d6267b); only docs differ. All 21 Pi arm configs of the three suites: model gpt-5.4-nano, prices 0.20 / 1.25 / 0.02 per million (OpenAI model page), margin placeholder 0.10. Budget test updated to 5 generations everywhere. Observed: `tests/test_experiments.py tests/test_config.py` 405 passed.
- 2026-12-16 11:43 local: noise runs started for all three suites in parallel (`experience/gpt-5.4-nano/_logs/noise-*-20261216-114333.log`).

- 2026-12-16: **Noise runs stopped** at $0.50 (99 trials): Morgan decided the suites must be harder first; a noise floor at 0.8–0.95 would be thrown away.
- 2026-12-16: **Decision (Morgan): write harder tasks** for all three suites, as in the 2026-12-07 rounds, rather than add a "no reasoning" level.
- 2026-12-16: **Seed on all 50 tasks per suite, gpt-5.4-nano low, k = 3** (`experience/gpt-5.4-nano/_calibration/`; calibration of a fixed harness, splits re-dealt afterwards, so no experiment's held-out score exists): python_functions ~0.80 with 29 always solved (7 tasks lost all trials to the spend limit, see below); bug_fix 0.90, 38 always solved; workspace_questions 0.79, 32 always solved. Means per task: `scratchpad/calib-<suite>.json` (to copy into the log's evidence when final).
- 2026-12-16: **Tooling for authors:** a per-task probe that scores Pi on just the named tasks through `[suite] tasks_dir` (3 trials, about $0.01 a task); checked against the calibration (`widest_route` 0.05, `slugify` 1.0). Drafts are checked with `check-suite-tasks.py --tasks-dir`. Blind review swaps the reviewer's own solution in for the reference and requires the same check to pass.
- 2026-12-16: **Blocked: the OpenAI key hit its configured spend limit** (about $20: $18.37 through 2026-12-10 plus $2.80 today). Account credit doesn't lift a project or key limit. Remaining plan needs about $40 more (authoring probes $2–4, re-calibration $2, noise $10, climbs $25). Waiting on Morgan to raise the limit.

- 2026-12-16: **Decision (Morgan): $10 of OpenAI spend for the rest of this work.** The full plan (about $40) is out. New scope: harden and climb **python_functions only** (the suite that never had a climb); bug_fix and workspace_questions keep their gpt-5-nano results. Budget plan: authoring probes about $1, re-calibration of all 50 tasks at k = 3 about $0.65, noise 3 runs at k = 3 about $1.20, climb (overseer + null, 3 generations, k = 3) about $3.50; about $3.50 held back for a second hardening pass. Cost of the cut: at k = 3 the minimum detectable effect is about 0.15 instead of about 0.08.
- 2026-12-16: Key unblocked after Morgan raised the key limit and added org credit (first a key-limit error, then `insufficient_quota`). Budget counted from here.
- 2026-12-16: python_functions arms (climb, null, four team arms): k = 3, `max_usd = 3.5` per run (includes the overseer's API-equivalent cost, about $0.3 a proposal, so OpenAI spend stays under about $2 per arm); climb arms 3 generations. Tests updated to pin this; observed `tests/test_experiments.py tests/test_config.py` 405 passed.
- 2026-12-16: Two author agents started, 10 replacement tasks each (themes kept), drafts in `scratchpad/drafts/pf-{A,B}`, at most 25 probe calls each.

- 2026-12-16: **Authors done.** A: 1 accepted (`min_bracket_insertions` 0.20), 2 borderline (~0.55), about 45 written, 8 probe calls. B: 5 accepted (0.28–0.33), about 45 written, 14 probe calls. Both report that gpt-5.4-nano solves almost any precisely specified procedure, and falls into a working trap only about 1 try in 3. B's three accepted search tasks share one trap family (a resource that refills).
- 2026-12-16: **Correction:** the 7 python_functions tasks I briefed the authors as scoring 0.00–0.10 had scored 0 only because of the spend-limit errors. Re-probed (k = 3): 0.90–1.00. Real baseline on all 50 tasks: **0.925**. Projected with the 6 accepted: 0.84; with the 2 borderline too: 0.82. About 16 replacements at 0.3 are needed for 0.70.
- 2026-12-16: **Decision (Morgan): stop and write it up.** No climb on gpt-5.4-nano. The config and test changes on this branch were reverted, so the repo's configs still say what produced the reported results (gpt-5-nano), even though that model no longer runs. The 8 draft tasks are kept outside the suite in `docs/research/harder-python-functions-gpt-5.4-nano/` (all pass `check-suite-tasks.py --tasks-dir`; no blind solve yet). findings.md gains week 9; the follow-ups table in CLAUDE.md gains the retired-model row.
- 2026-12-16: Spend today: $2.80 before the $10 budget (probes, stopped noise, calibration up to the key limit) and $1.52 after it, $4.32 in all; $22.69 overall.
- 2026-12-16: **Decision (Morgan): climb python_functions on the unchanged suite** (gpt-5.4-nano, k = 3, 3 generations, null arm). Noise floor first, 3 runs at k = 3 (`experience/gpt-5.4-nano/pi-python-functions/noise-20261216-212143/noise.json`): run scores 0.957, 0.905, 0.885; mean 0.916, sd 0.037, MDE 0.103, flip rate 0.60, $1.09. A child would need 0.916 + 0.103 = 1.019 to be promoted, above the 1.0 maximum, so no child can be kept. **Decision (Morgan): stop; the climb was not run.** The config branch for it was discarded unused. Spend today: $5.41 ($2.80 before the $10 budget, $2.61 of it after).

## Open questions

- Whether the overseer can find anything at 80–95% seed scores. If not, the honest result is "no headroom on this model", not "the overseer can't improve harnesses".

## Out of scope

- A "no reasoning" level (`none`) across config, gateway and the three adapters.
- Harder tasks for gpt-5.4-nano.
- Re-running the team comparison.
