# Eval sets with headroom, a noise floor, and the first real climb

## Goal

Get from "the loop works on demo suites" to "the overseer built a specialized harness for each of a few eval sets, and we can say whether the gain is real". That needs three things the repo doesn't have yet: eval sets big enough and hard enough to climb on, a measured noise floor for each, and a real run of the loop next to its null control.

Principles this is held to: [P1](../docs/FOUNDING_PRINCIPLES.md) (measure noise first), P7 (splits are walls), P9 (conservative selection), P14 (seed at 30–70%), §6.3 (arms).

## Where things stand (2026-11-29)

- Two demo suites. `exact_answer` has 6 search and 4 held-out tasks and no validation tasks; the one real Pi run scored 0.83 on search. `python_functions` has 6 tasks. Neither can support a climb: one flipped task moves the score by 17 points, and `exact_answer` is already near its ceiling.
- The loop, gateway, container isolation, scoped proposals, attempt evidence and citation checks are shipped and pushed. No real containerized trial has run yet.
- Selection uses a fixed `promotion_margin` (0.05 in the experiments). Nothing measures the noise floor.
- Evaluation is almost free at `gpt-5-nano` prices (6 trials cost $0.0014). The overseer, capped at $1.00 per proposal, is the real cost. So task count and k are bounded by authoring effort, not dollars.

## Approach

Five phases, in order. Each ends in something observable.

### Phase 1: three eval sets

Each set is one suite behind the existing `Suite` contract, with deterministic grading and no LLM judge. Defaults, chosen so the harness plausibly matters and grading stays simple:

| Suite | Task | Grader | Why the harness should matter |
|---|---|---|---|
| `python_functions` (grown) | Implement a function to a description | Hidden tests in the verifier container (exists) | Test-before-finish habits, tool choice, retry on failure |
| `bug_fix` (new) | A small module with a planted bug and a failing symptom described in words; fix it | Hidden tests in the verifier container (reuse the `python_functions` verifier) | Needs reading, locating and editing, not just writing |
| `workspace_questions` (new) | A workdir of several files (logs, CSVs, configs); answer a question that needs combining them | Normalized exact match (reuse the `exact_answer` grader) | Multi-step tool use and context handling |

Size and split per suite: **50 tasks: 30 search, 8 validation, 12 held-out**, disjoint by id, stratified so each split has the same mix of difficulty.

Why 30 search tasks: with binary rewards near 0.5 and k = 3, two candidates' scores differ by a standard error of roughly 0.075, so the smallest gain we could call real is about 0.15. With 16 tasks and k = 2 it would be about 0.25. This is a rough bound that treats trials as independent; phase 3 replaces it with a measurement.

Authoring rules:
- Tasks are written by hand or generated and then hand-checked. Every task ships with a reference solution that the grader scores 1.0, and a test asserts that for every task (P2).
- `Grade.detail` never reveals the expected value or hidden tests.
- `bug_fix` reuses the verifier; extract the shared part only once the second suite needs it, not before.
- `exact_answer` stays as a smoke-test suite. It isn't one of the three.

### Phase 2: calibrate difficulty (first real containerized runs)

1. Build the images (`scripts/build-images.sh`) and run `uv run pytest -m docker`.
2. `hive eval` the Pi seed on each suite's search split with `OPENAI_API_KEY` set. This is also the first real containerized trial, which closes the top row of the follow-ups table in CLAUDE.md.
3. Check the seed lands at 30–70% (P14). If it's above, add harder tasks or drop easy ones; if below, the reverse. Adjust tasks only, never the grader, and re-stratify the splits.
4. Check the 50 MB attempt-evidence cap against the real Pi traces (open follow-up).

### Phase 3: noise floor

Add `hive noise <config> --runs N`: evaluate the unchanged seed N times on the search split and write `noise.json` in the run directory with the score per run, the standard deviation, and the minimum detectable effect. Then:

- set each experiment's `promotion_margin` from its measured MDE (the toml stays the single source for the value; the noise file is the evidence for it);
- pick k from the per-task flip rate;
- have `hive run` warn when an experiment has no noise record for its suite, model and k.

This is the deferred noise-floor run from [scaffold-contracts-and-loop.md](scaffold-contracts-and-loop.md). The lower-bound selection rule stays deferred; a measured margin is enough for a first climb.

### Phase 4: the climb

Per suite, two arms from the same Pi seed with the same budget and config:

- **HIVE overseer** (`claude_code`): 5 generations, unscoped (`scopes = []`).
- **Null overseer**: same loop, unchanged copies. Shows how far the score rises by chance.

Pi only. A second framework comes after there is a result worth porting. Scoped multi-proposal generations stay off until the margin question in [harness2-adoptions.md](harness2-adoptions.md) §2 is settled against the measured noise.

Expected cost per suite: about $5 for the overseer arm plus cents of evaluation. Set `max_usd` to 8.0 per run.

### Phase 5: read the result

- Score each arm's final harness once on held-out (P7).
- Report, per suite: seed vs. final on search and on held-out, the null arm's drift, the noise floor, cost, and what the overseer actually changed.
- Run each final harness on the other two suites. A harness that wins on its own suite and not on the others is the evidence for "specialized".

## Decisions

- 2026-11-29: **Eval sets come before the lower-bound selection rule and before a second framework.** Without sets that have headroom, neither can be tested.
- 2026-11-29: **Deterministic graders only.** Judges add cost and variance (§11), and "simple" was the ask.
- 2026-11-29: **Three suites share two graders.** Fewer evaluator bugs to chase (P2), and the suites still differ in what they demand of the harness.
- 2026-11-29: **The noise floor is a command, not a script.** P1 makes it a precondition for every experiment, so it should be one documented step.
- 2026-11-29: **The first real containerized trial is folded into phase 2** rather than run separately.

## Open questions

- The three suite choices are defaults. Swap any of them before phase 1 starts; after tasks are written it costs real time.
- Total dollar cap for this piece of work. The plan assumes about $30 across three suites and both arms.
- 12 held-out tasks give a coarse final number (one task is 8 points). If the held-out result is the headline of the report, grow held-out to 20.
- What the validation split is used for in this round. The loop selects on search and reports on held-out; validation is reserved so a later choice (say, between runs) has clean tasks to use.

## Out of scope

- Lower-bound selection, valve diversity, the topology compiler, Harbor datasets as a suite.
- Deep Agents and Strands climbs.
- The `python_functions` forged-result-line fix. It matters once the overseer could exploit it; watch for it in the phase 4 traces and fix it then if it shows up.

## Progress log

- 2026-11-29: Plan written. No code yet.
- 2026-11-29: **Phase 1 built** by a workflow of Opus 5.5 subagents: one foundation agent, 14 authoring batches each followed by a reviewer who solved every task blind before opening the reference, then one agent per suite for duplicates, labels and splits.
  - **Suites:** `python_functions` (grown from 6), `bug_fix` and `workspace_questions`, 50 tasks each, 30 search / 8 validation / 12 held-out, stratified by difficulty.
  - **Shared graders, extracted now that a second suite needs them:** `hive/suites/hidden_cases/` (the verifier and runner, moved out of `python_functions`), `answer_matching.py` (moved out of `exact_answer`), `task_dirs.py` (loading rules for directory-per-task suites).
  - **One check for a task:** `uv run python scripts/check-suite-tasks.py <suite> [id ...]`, the same function the tests run per task id. It checks the format, that the reference scores 1.0 through the real grade path, that the no-op scores below 1.0 (stub 0 for `python_functions`, shipped bug below 1.0 for `bug_fix`, a wrong answer 0 for `workspace_questions`), and that `Grade.detail` leaks nothing.
  - **`bug_fix` tasks may have several source files.** Every `.py` under `src/` is graded; files the agent adds are not; module names that shadow the standard library are rejected.
  - **Behaviour change:** a symlinked `solution.py` is refused instead of followed. On the docker backend it could otherwise point at a host file.
  - **Dropped as near-duplicates:** `compare_versions`, `simulate_lru_cache` (replaced by `compare_poker_hands`, `match_orders`), `eval_rpn` (replaced by `records_to_columns`) in `python_functions`; `http_request_builder`, `sales_table_sorting` in `bug_fix`; `orders_database_pool_size`, `new_checkout_host_rollout` in `workspace_questions`. A near-duplicate pair split across search and held-out would leak held-out, so one of each pair goes.
  - **Experiments:** `pi-{python-functions,bug-fix,workspace-questions}.toml` and a `-null` twin of each (5 generations, k = 3, `max_usd` 8.0), plus scripted dry runs for the two new suites.
- 2026-11-29: **Phase 3 code built:** `hive noise <config> --runs N` writes `noise.json` (run scores, sd, MDE = 1.96 × √2 × sd, flip rate, cost). `hive run` warns when no record matches the experiment or the margin is below the MDE. The margin itself stays in the toml.
- 2026-11-29: Observed after the first workflow: `uv run pytest -q` 2292 passed, 19 deselected (docker); all 150 tasks pass the check; splits final in all three suites.
- 2026-11-29: **Difficulty labels are estimates.** No task has been run against the Pi seed. Phase 2 measures them; labels that move mean re-dealing splits, which must happen before any held-out score.
- 2026-11-29: Second workflow started to close gaps the first one reported: blind review of the two late `python_functions` tasks, a floor and a budget cap for the noise command, an adversarial review of the grader code, and one split-dealing procedure for all three suites (the first pass left three different ones, with their scripts outside the repo).
- 2026-11-29: **Second workflow done.** Observed afterwards: `uv run pytest -q` 2380 passed, 19 deselected (docker); all 150 tasks pass `check-suite-tasks.py`; `deal-suite-splits.py` reports 0 tasks to move in each suite.
  - **One split procedure replaced the three.** `deal_splits()` in `hive/suites/split_dealing.py`: quotas by largest-remainder rounding, each difficulty fills search, validation, held-out with pinned tasks first, then same-difficulty swaps even out the themes. `scripts/deal-suite-splits.py <suite> [--write]` applies it, and the tests assert the shipped splits equal the deal. Re-dealing moved 85 tasks (25, 34, 26); no held-out score existed yet, so nothing leaked. The swap step is a local search with no proof; a test fails if a theme ever ends up uneven.
  - **`theme` is a required key in task.toml**, checked against each suite's `THEMES`. Tasks the dry-run seeds name are pinned to search through `PINNED_TO_SEARCH` in each suite's `checks.py`.
  - **Grader review found and fixed seven holes.** The ones that matter: a missing runner or cases file scored 0 instead of erroring (now `GraderError`, recorded as `grader_error`, via a ready line the runner writes before any candidate code runs, P8); a solution that left a background process could hang grading on the host; a solution could flood the result stream and exhaust memory (capped at 1 MB on the host); exception names from candidate code went into `Grade.detail` unbounded (now identifiers of at most 64 characters, at most 6 kinds).
  - **Noise command:** the suggested margin is `max(MDE, one score step)`, where a step is 1 / (search tasks × k), so a chance sd of 0 can't suggest a margin of 0. `hive noise` stops before a run that would pass `[loop] max_usd` and refuses to write a record from fewer than 3 runs. The record keeps the agent and suite settings, and `hive run` warns when they differ. Record schema is version 2.
  - **Blind review of the two late tasks:** both solved 1.0 from the description alone. `compare_poker_hands` gained cases for four hand-rank pairs that were never compared.
- 2026-12-05: **Phase 2 step 1 done.** Disk freed up (55 GB), so `scripts/build-images.sh python pi` ran: `hive-pi:0.75.3` built (805 MB), pinned Python base pulled. Observed: `uv run pytest -m docker -q` 17 passed, 2 skipped (the Deep Agents and Strands images, not built because this plan is Pi only); `uv run pytest -q` 2380 passed. Pi 0.75.3 and Claude Code are on `PATH`.
- 2026-12-05: **Decision: the overseer runs on the Claude subscription login, the trials stay on `openai/gpt-5-nano` with an API key.** Subscription credentials may not be routed through the gateway or Pi (Anthropic's legal and compliance page, as reported by a docs check), and the suites are sized for `gpt-5-nano`. Under subscription sign-in the overseer's `total_cost_usd` is a client-side estimate, so `[loop] max_usd` counts API-equivalent dollars for that half.

- 2026-12-10: **Done: calibration, noise and the first climbs** (open follow-up removed from CLAUDE.md). Suites calibrated against the Pi seed (wq ~0.32, pf ~0.72, bf ~0.68); k = 5 noise per suite sets the margins (0.073 / 0.076 / 0.095); containerized trials ran throughout. Climbs: wq 5 generations and bug_fix 3, each with a null arm; no promotion. Details and numbers in [research-oversight.md](research-oversight.md) and [docs/findings.md](../docs/findings.md).

## Left open by this work

- Phases 2 (from step 2), 4 and 5 need `OPENAI_API_KEY`, which is still unset. The images are built as of 2026-12-05.
- Every difficulty label is an estimate until phase 2. After relabelling, run `scripts/deal-suite-splits.py <suite> --write` before any held-out score.
- `hive/sandbox/docker.py` `_run_attached` reads a container's whole stdout into memory, so the 1 MB cap on verifier output is only applied after the read on the docker backend.
- A timeout before the runner's ready line still scores 0 on docker, because the line may not be flushed when the container is killed.
- `experiments/dryrun-exact-answer.toml` has `promotion_margin = 0.05`, below its one-step floor of 1/12, so `hive run` warns once a noise record exists for it.
- `python_functions/DESCRIPTION.md` and `bug_fix/DESCRIPTION.md` don't yet mention the output cap or that grader faults are reported as errors.
- The answer parser accepts full-width digits as numbers. No wrong answer passes; the rules text just says "digits".
