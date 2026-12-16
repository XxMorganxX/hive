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
| 2026-12-07 | `.gitignore` rule `jobs/` anchored to `/jobs/`; the missing fixture `workspace_questions/server_build_wirefmt_version/files/packages/jobs/pyproject.toml` committed | The unanchored rule (meant for Harbor run outputs) hid a task fixture. Every clean clone, including the run worktree, had a broken task that couldn't be answered. The main working tree had the file, so its tests passed and hid the bug. | 513c054 (branch harder-suites) |
| 2026-12-07 | `run_meta.json` gains `process` {pid, hostname} | The console can tell a killed run from a live one (a SIGKILL never reaches the finally block) | b2b84f1 (branch run-data-tracking) |
| 2026-12-08 | Branch `integration` = `run-data-tracking` + `harder-suites` (clean merge) | One tree with the Pi team build, the rewritten code suites and the fixture fix, so runs and tests use the same code | 6bd802d |
| 2026-12-08 | Gateway: the upstream timeout is a deadline on the whole call (default 300 s), recorded as 504 `upstream_timeout`; `close_trial` waits a 10 s grace, then shuts down the provider sockets of calls still running (still recorded `in_flight_at_close`, spend marked a lower bound) | Trials ran 20-35 min against a 300 s timeout. The old timeout was per socket read (600 s), so a trickling stream never timed out, and `close_trial` waited 605 s for in-flight calls after the container was already gone | 1bded9b |
| 2026-12-08 | Every Pi arm of the three climb suites: `trials_per_task = 5`, `max_model_calls_per_trial = 150` | D8: one k and one call cap for every arm of a suite; k = 5 for the climbs (decision in force) | f590a5b |
| 2026-12-08 | `proposal.json` gains `session_id`, `duration_s`, `num_turns`, `usage`, `transcript`; `overseer/gen-NNN/transcript.jsonl` (copy of the headless Claude Code session) or `transcript.MISSING` with the reason. New contract type `OverseerSession` on `Proposal.session` (optional); the Claude Code overseer fills it from its result object and finds the transcript at `$CLAUDE_CONFIG_DIR or ~/.claude` `/projects/<cwd slug>/<session_id>.jsonl` (any project dir as fallback) | Review any proposal after the fact: what the overseer read and did, and its tokens and time, not only its dollar estimate. Provider details stay in the overseer (P5); a lost transcript never fails a run | 87e3833 |
| 2026-12-08 | `candidates/<id>/diff_vs_parent.patch` for every child snapshot (seed has none); `diff_vs_parent.patch` joins `lineage.json` as non-content in `hive/candidate.py` | The console's proposal screen shows what changed without recomputing it; ignoring it keeps every snapshot's id unchanged (P4) | 87e3833 |
| 2026-12-08 | `run_meta.json` rewritten after every evaluation, proposal and generation boundary (`spent_usd`, new `updated_at`, new `generation_times`); `generations.jsonl` rows gain `generation_started_at`, `generation_ended_at`; JSON records written by temp file + rename | Live spend and progress without deriving them from in-flight files; no half-written reads | 87e3833 |
| 2026-12-08 | `events.jsonl` in the run dir: one line per step (`run_start`, `generation_start`, `proposal_done`, `eval_start`, `eval_done`, `decision`, `heldout_done`, `run_end`, `error`) | A cheap live feed for the console and a timeline for the write-up | 87e3833 |
| 2026-12-08 | `hive eval CONFIG --candidate DIR --suite NAME [--split heldout] --into RUN_DIR` writes `RUN_DIR/crosssuite/NAME/` (report.json, execution.json, trials/) | Morgan's cross-suite decision (2026-12-07): the specialization evidence stays in the run's own directory | 87e3833 |
| 2026-12-08 | Docker backend: every container and network also carries `hive.sandbox.owner.{host,pid,started}`; `open_backend` calls `DockerBackend.sweep_dead_runs()` after `check_available`, removing the resources of runs whose owner pid is gone from this host (pid-reuse guarded by the process's start time). Unowned leftovers (older code) go only when nothing of their run is running and its newest resource is ≥ 2 h old (`SWEEP_UNOWNED_MIN_AGE_S`). Another host's runs, live pids and the run's own label are kept; failed removals are logged, never raised | Four SIGKILLed or crashed runs never reached `close()` and left 16 per-trial networks; a later `docker network create` failed with "all predefined address pools have been fully subnetted" and killed a noise measurement. Parallel runs share one Docker, so the sweep must never touch a live run's resources | 4c1c3c9 |
| 2026-12-09 | Claude Code overseer: each `context/history.json` entry gains `attempt_dir` (`context/attempts/<name>` when that child's files are in the brief, else null); the prompt says only attempts under `context/attempts/` can be cited. Workspace copy only: `generations.jsonl` unchanged | In the wq climb, generation 4's overseer cited `context/attempts/gen-001/diff.patch`, which had rolled out of the 2-generation attempt window. It learned of gen-001 from history. The proposal was marked unjustified and never scored, so the run's most expensive proposal ($0.32) was wasted | ad13418 |
| 2026-12-09 | bug_fix climb arms: `generations = 3` (was 5) | Morgan: shorter climb to stay under the $20 OpenAI cap after the wq climb cost $5.37 | 4d6267b |
| 2026-12-07 | Baseline before this work: commit 8f2ba84 (three 50-task suites, shared graders, `hive noise`) | Starting point | 8f2ba84 |

## Findings (plain words, for the report)

- 2026-12-07: **The isolation setup works end to end on a real model.** The first real containerized trial ran: container, then the gateway, then OpenAI. The gateway recorded the provider's error and classed it `quota`. All 6 trials errored because the OpenAI account has no active billing. No money was spent, and the failure was classified correctly rather than scored as a wrong answer (P8). Run: `experience/pi-exact-answer/eval-20261207-221640`.

- 2026-12-07: **Throughput is fine; overhead is about 20%.** Measured during calibration: 7–9 trials per minute per eval at concurrency 4, with slots 98–99% busy. A typical trial slot is about 31 s: about 25 s of agent run (mostly round trips to gpt-5-nano, about 10 calls) and about 6 s of Docker work (network plus sidecar setup about 2.7 s, sequential teardown about 2.2 s, verifier container about 1.35 s). Nothing is serialized. The host was heavily loaded (load average 105–119 on 10 cores) because three evals and a test suite ran at once. Possible speed-ups that don't change what is measured: higher concurrency, asynchronous teardown, a pool of pre-made single-use networks. Reusing verifier containers or sidecars across trials would weaken isolation, so we don't. Evidence: the scratchpad `docker events` captures and `hive/sandbox/docker.py:545-591`.
- 2026-12-07: **Validity note on latency.** `wall_clock_s` includes `docker run` create and start (about 1 s median, 3.7 s p90 under load) and Node start-up, both of which slow down when the host is busy. Latency comparisons across arms (week 8) must hold concurrency and host load fixed, or use the controller-measured wall clock the team work adds (D16 in [pi-team-topologies.md](pi-team-topologies.md)).

- 2026-12-07: **Week 2–3 baseline: plain Pi (gpt-5-nano, thinking low, k = 3) on each suite's 30 search tasks.** 270 trials, 0 errors, $0.38 in total.
  - python_functions: **0.947** (22 tasks always solved, 0 never, 8 mixed). Far above the 30–70% band (P14).
  - bug_fix: **0.853** (15 always, 0 never, 14 mixed). Above the band.
  - workspace_questions: **0.311** (3 always, 12 never, 15 mixed). In the band.
  - Max model calls in one trial: 8, 16 and 40. workspace_questions comes close to the 50-call cap.
  - The difficulty labels written at authoring time were far too pessimistic for the two code suites: gpt-5-nano solves nearly every "hard" function task.
  - Reports: `experience/pi-{python-functions,bug-fix,workspace-questions}/eval-20261207-222749/`.
- 2026-12-07: **Decision (Morgan): write harder tasks** for python_functions and bug_fix, rather than lower the model's thinking level or drop the suites. workspace_questions goes ahead to the noise run and the climb.
- 2026-12-07: **Calibration on validation and held-out (my call).** To choose which tasks to replace, the unchanged seed is scored once on validation and held-out of the two code suites. Output goes to `experience/_calibration/`. This is calibration of a fixed harness before any experiment. The overseer never sees it, and the splits are re-dealt after the new tasks land, so no held-out score of any experiment exists yet (P7 holds). The alternative, replacing only search tasks, would leave the splits unbalanced in difficulty.

- 2026-12-07: **Seed on all 50 tasks of the two code suites** (search, validation and held-out together; k = 3): python_functions **0.937** (36 of 50 always solved), bug_fix **0.841** (25 of 50 always solved). Partial credit (the share of hidden cases passed) keeps even the hardest existing tasks at 0.33–0.6 for python_functions. A replacement task therefore has to make a typical first attempt fail most of its cases, not just one edge case. Replacement plan: 33 always-solved python_functions tasks (all but the three pinned to search) and 20 of the 25 always-solved bug_fix tasks. Each new task keeps the theme of the one it replaces. The plan comes from a brief on what trips the seed, built from its real traces, and every new task is solved blind before it is accepted. Then the seed is re-measured and the splits re-dealt. Projected seed mean if the new tasks land near 0.3: about 0.48 and 0.56.


- 2026-12-07: Run worktree created at 8f2ba84. Smoke eval on `exact_answer` ran: infrastructure OK, OpenAI billing inactive, so it's blocked on Morgan. Contacted the console session and agreed on the data contract above. Started a design workflow for Pi team topologies and an audit of what the loop records.

- 2026-12-08: Integration branch and the timeout fix. `integration` is `run-data-tracking` with `harder-suites` merged (no conflicts); observed `uv run pytest -q` on the merge: 2563 passed, 185 skipped, 0 failed (the `server_build_wirefmt_version` failure is gone). Timeout bug, root cause in `hive/gateway/gateway.py`: `DEFAULT_UPSTREAM_TIMEOUT_S = 600` was a per-read socket timeout, not a per-call one, and `close_timeout_s` defaulted to upstream + 5 = 605 s, so after a timeout kill the trial was not recorded until the stuck provider read ended (up to ~10 min per stuck call, longer under host load). The loop builds the gateway with defaults (`hive/loop.py:203`), so every real run had this. The docker attached run and the host process group were already bounded (timeout + 10 s start allowance + TERM grace + 15 s kill wait). Fix (1bded9b): a whole-call deadline timer that shuts the upstream socket down, `upstream_timeout` (504) in the ledger, and a 10 s close grace after which stuck calls are aborted. Tests written first and seen failing for the expected reason: `test_an_upstream_timeout_becomes_a_504_recorded_as_a_timeout` (was 502), `test_the_upstream_timeout_bounds_the_whole_call_not_each_read` (chat and responses streams; error_code was None), `test_close_trial_aborts_calls_still_running_after_its_wait` (request thread still alive), `test_the_default_close_wait_is_a_short_grace_not_the_upstream_timeout` (605 > 15), and in `tests/test_evaluate.py` `test_a_stuck_provider_call_delays_the_trial_by_at_most_the_close_grace` (old code: 30.0 s against a 15 s bound). One flake found and fixed on the way: the socket timeout and the deadline timer can fire together, so a socket `TimeoutError` also counts as `upstream_timeout`. Ledger and outcome keys unchanged; `upstream_timeout` is a new error code value. Configs (f590a5b): every Pi arm of the three climb suites now has k = 5 and the 150-call cap (D8); the arm-fairness test stays green and a new test pins both values. Observed on f590a5b: `uv run pytest -q` 2586 passed, 185 skipped, 0 failed; `uv run pytest -m docker -q` 17 passed, 2 skipped. Not done: `run-console` not merged yet; `hive-runs` not moved onto `integration`; `[loop] max_usd` (8.0) not revisited for k = 5.

- 2026-12-08: **Console data gaps closed** (item 4 below), on `integration`. Already present before this work: `run_meta.process`, `arm`, per-candidate `topology` (lineage and rows). Added: the overseer session record and transcript, a diff per child snapshot, live `run_meta.json` spend and generation times, `events.jsonl`, and `hive eval --suite --into` for cross-suite reports. Tests written first and seen failing for the expected reason (the contract type, the CLI flags and the patch name did not exist): 5 in `tests/test_claude_code_overseer.py` (session fields, transcript found under `$CLAUDE_CONFIG_DIR`, missing transcript with a reason, failed run keeps its session, non-JSON output), 7 in `tests/test_loop.py` (proposal keys + transcript copy, MISSING note, null overseer, diff patch and unchanged id, event order, error event, live spend and generation times), 1 in `tests/test_candidate.py`, 3 in `tests/test_cli.py`. The fake claude now reports a session and writes its transcript only under `$CLAUDE_CONFIG_DIR`, so tests never write into `~/.claude`. One pinned test changed on purpose: the generation-row field set gains the two time keys. Observed: `uv run pytest -q` 2602 passed, 185 skipped, 19 deselected, 0 failed, first run (no flake). Not done: telling the console session (`cs-4701-b5`) the additions below, merging `run-console`, moving `hive-runs` onto `integration`.

- 2026-12-07: Billing fixed. The smoke eval re-ran: Pi seed 5/6 on `exact_answer` search (k = 1), $0.0012, docker isolated (`eval-20261207-222719`). Calibration started on all three climb suites' search splits (k = 3, concurrency 4 each, run in parallel).

- 2026-12-08: **Resumed after Docker Desktop stopped.** The k = 5 noise runs started before the compaction died in their first repeat (partial dirs `pi-workspace-questions/noise-20261208-033418` and `pi-bug-fix/noise-20261208-033417`, which are not to be used). Docker restarted, `hive-runs` moved onto `integration` 06b7855, and the noise runs relaunched (workspace_questions and bug_fix in parallel, then python_functions) under `caffeinate`.
- 2026-12-08: **Team smoke (Docker), and the first team failure mode.** `hive eval pi-bug-fix-team-manager-worker --split validation --trials 1` gave 8 trials, 0 errored, $0.021, score 0.27 (`experience/_smoke/pi-bug-fix-team-manager-worker/eval-20261208-041318`). The plumbing works: per-agent gateway labels (`main`, `worker-0`, `checker-1`), `team_summary.json`, blocked time and coordination-token share are all recorded, with 0 unattributed calls. **Finding: removing edit and write does not make the manager delegate.** The pre-registered manager has `bash`, and in 3 of 8 trials it spawned no worker and rewrote files itself through shell heredocs, `applypatch`, perl and python one-liners. gpt-5-nano mangles those (an unterminated triple-quoted string, literal `\n` written into the source), so the file no longer loads: 3 of 8 trials ended in a SyntaxError, scoring 0. The seed scored up to 1.0 on those tasks and had no SyntaxError in any calibration trial. When the manager did delegate (5 of 8), the coordination-token share was 3–14%. Per D14 the arm is not changed; this is reported as a failure mode, and a refined arm (no `bash` for the coordinating role) is the week 6–7 refinement candidate.

- 2026-12-08: **Disk full; trace files were quadratic.** The relaunched noise runs died with `No space left on device` (226 MB free), and the Docker daemon wedged with them. Cause: Pi's `--mode json` prints a `message_update` event per streamed token, each carrying the whole message so far, so `trace/events.jsonl` (and a helper's `events.ndjson`) grows with the square of the answer. One 39 MB file held 38 MB of these lines; the same conversation is 44 KB in Pi's session file, and `message_end` carries every final message. Across `experience/` these files were 58 GB. Nothing in HIVE reads `message_update`. Fix 40feeab (subagent, test-first; my re-run: `uv run pytest -q` 2613 passed, 185 skipped, 0 failed with Docker unreachable; `-m docker` 17 passed, 2 skipped): both writers drop those lines and keep every other line byte for byte. Existing files: **Morgan chose to gzip them in place** (lossless): 58 GB became 6.3 GB, and 48 GB is free. Every `trace/events.jsonl` and `events.ndjson` written before 40feeab is now `*.gz`. Docker needed a restart (a stale backend process, killed once its VM was already down). A smoke after the fix: a whole 8-trial eval directory is 3.8 MB, about 1% of before. Note for the open CLAUDE.md follow-up on the 50 MB attempt-evidence cap: with these lines gone, real traces are 0.2–0.3 MB.
- 2026-12-08: **Refined team arm (Morgan: yes).** `harnesses/pi-team-manager-worker-strict` is the pre-registered manager-worker team with `bash` taken from the manager, and nothing else changed (pinned by two tests in `tests/test_experiments.py`; 1efbb4f). Its arm is `fixed:manager-worker-strict` on bug_fix. Smoke on the same 8 validation tasks, k = 1: **0.91** (the pre-registered team scored 0.27); it delegated in 8 of 8 trials, with a coordination-token share of 6–17% and 0 SyntaxErrors (`experience/_smoke/pi-bug-fix-team-manager-worker-strict/eval-20261208-061134`). One trial per task, so a hint only; the scored arm runs at k = 5 in phase A.
- 2026-12-08: **Budget plan (Morgan): no separate noise run per team arm.** Each team arm's spread comes from its own 5 trials per task and the seed's noise record. The queue (`phase-a.sh` in the scratchpad) runs the k = 5 noise for the three suites, then a seed eval on bug_fix search as a latency reference, then the five bug_fix team arms one at a time, so host load is equal across arms for the latency comparison. Each step stops if the summed trial spend would pass $19 or free disk drops under 15 GB. Phase B (the climbs) starts after the margins are set from the noise records.

- 2026-12-08: **k = 5 noise floors and margins (0846dae).** Seed on search, 5 runs × 150 trials each:

  | Suite | Mean | sd | MDE, set as margin | Flipping tasks |
  |---|---|---|---|---|
  | workspace_questions | 0.320 | 0.026 | 0.073 | 24/30 |
  | python_functions | 0.724 | 0.027 | 0.076 | 26/30 |
  | bug_fix | 0.676 | 0.034 | 0.095 | 29/30 |

  Records: `experience/pi-workspace-questions/noise-20261208-061352`, `pi-python-functions/noise-20261208-073425`, `pi-bug-fix/noise-20261208-073313`. Every arm of a suite carries the same margin. k = 5 cut the workspace_questions margin from 0.158 (k = 3) to 0.073.
  - The bug_fix noise needed a re-run: its first attempt failed `docker network create` with "all predefined address pools have been fully subnetted". Four dead runs had left 16 networks and 39 containers behind. I removed them, keeping every live run's resources. The fix, 4c1c3c9 (subagent, test-first; my re-run gave 2623 passed, 0 failed), labels each resource with its owner process and sweeps dead runs' leftovers when a Docker backend opens.
- 2026-12-08: **Team arms on bug_fix, k = 5, search (150 trials each), run one at a time** after a fresh seed eval (`_teamphase`), so host load is equal across arms:

  | Arm | Search | Held-out | $/trial | Wall s, median/p90 | Calls, median | Trials that delegated | Coordination share | SyntaxError |
  |---|---|---|---|---|---|---|---|---|
  | seed (single agent) | 0.704 | (the climb measures it) | 0.0014 | 25/41 | 7 | – | – | 3 |
  | manager-worker | 0.625 | 0.681 | 0.0024 | 41/65 | 14 | 99/150 | 0.08 | 6 |
  | manager-worker-strict (refined) | 0.685 | 0.785 | 0.0024 | 41/69 | 14 | 145/150 | 0.11 | 7 |
  | hierarchical | 0.514 | 0.491 | 0.0024 | 39/84 | 11 | 92/150 | 0.11 | 4 |
  | peer | 0.625 | 0.679 | 0.0048 | 39/100 | 28 | 150/150 | 0.18 | 22 |
  | self-decomposing | 0.727 | 0.784 | 0.0014 | 25/41 | 7 | **0/150** | 0 | 4 |

  0 `team_violation` trials. 1 errored trial (peer: Node ran out of memory, exit 134). Run dirs: `experience/pi-bug-fix-team-*/20261208-*`. Wall clock is the controller's.
  - **No team beats the single agent.** Each is within the noise margin (0.095) or below it. Hierarchical is clearly worse (−0.19). Teams cost 1.7–3.4× per trial and take about 1.6× longer at the median. Peer is the worst on cost, tail latency and broken files (22 SyntaxErrors).
  - **Given the choice, the model never splits work.** The self-decomposing team has optional delegation and used it 0 times in 150 trials, so it behaved exactly like the single agent: same cost, latency and calls, and a score within noise.
  - **Correction to the smoke finding.** At scale the pre-registered manager worked alone in 51 of 150 trials and scored 0.447 there, against 0.716 when it delegated. So the bash bypass is real and costly, but the loss comes mostly from weak solo work. SyntaxErrors were only 3 of the 51 solo trials; the 3-of-8 rate in the smoke was a small sample. Removing bash raised delegation from 99 to 145 of 150 and the score by +0.06 on search and +0.10 on held-out. Both are near the margin, so it is suggestive, not proven. Delegated trials score about the seed's level (0.70–0.72). Delegation itself adds nothing here.
- 2026-12-08: **Climbs (Morgan: workspace_questions and bug_fix only, to stay under $20).** The python_functions climb is dropped for budget. The overseer and null arms of a suite run side by side, workspace_questions first (`phase-b.sh`); the guard stops before passing $20. The run worktree is at 0846dae.

- 2026-12-09: **workspace_questions climb (overseer vs null, 5 generations, k = 5, margin 0.073)**: `experience/pi-workspace-questions{,-null}/20261208-193324`. **No promotion in either arm**, so the final harness is the seed.

  | Generation | Overseer child (search) | What it changed | Null re-measure |
  |---|---|---|---|
  | 0 (seed) | 0.327 | – | 0.320 |
  | 1 | 0.393 | `APPEND_SYSTEM.md` workspace protocol (inventory, read every note, compute with scripts) | 0.293 |
  | 2 | 0.367 | same protocol plus an explicit verify step | 0.333 |
  | 3 | 0.353 | extension `verify_once.ts`: one forced self-audit turn before stopping | 0.267 |
  | 4 | unjustified (cited a path outside its attempt window; not scored) | extension `script_not_eyeball.ts` | 0.320 |
  | 5 | 0.347 | shorter protocol | 0.300 |

  - Held-out, seed only: 0.483 (overseer arm's measurement) and 0.450 (null arm's).
  - Each child is below the bar (0.400), so the controller was right to reject each one alone. Taken together, though, all four scored children (0.347–0.393) sit above all six null re-measures (0.267–0.333). That's a hint of a small real gain (~+0.05) that one 5-trial evaluation can't resolve. It is not a claim: the children are different harnesses, and this was chosen after the fact.
  - The best child came first. Later proposals iterated on the same idea and scored lower, which is consistent with gen 1 having been partly lucky.
  - The null arm's spread across 6 measurements of one harness is 0.267–0.333 (range 0.067), within the k = 5 MDE of 0.073, so the margin is calibrated about right.
  - Loop defect found and fixed (ad13418): see the change log.
  - Spend: $3.79 OpenAI for both arms (estimate was $4.2); overseer ≈ $0.86 subscription estimate.

- 2026-12-09: **bug_fix climb (overseer vs null, 3 generations, k = 5, margin 0.095)**: `experience/pi-bug-fix{,-null}/20261209-090051`, run worktree at 4d6267b (includes ad13418). **No promotion in either arm.**

  | Generation | Overseer child (search) | What it changed | Null re-measure |
  |---|---|---|---|
  | 0 (seed) | 0.698 | – | 0.702 |
  | 1 | 0.725 | extension `pycheck.ts`: after each `.py` edit, compile + import + rough undefined-name check, errors fed back to the model | 0.670 |
  | 2 | 0.722 | `APPEND_SYSTEM.md` bug-fix protocol | 0.698 |
  | 3 | 0.707 | extension `review_once.ts`: one forced boundary-check turn | 0.722 |

  - Seed held-out: 0.775 (overseer arm) and 0.724 (null arm).
  - The overseer's children (0.707–0.725) sit inside the null arm's spread (0.670–0.722). Unlike wq, there is no hint of a gain.
  - **Consistency, a possible effect.** The pycheck child's mean spread across a task's 5 trials was 0.112. The seed's was 0.180–0.199 over 5 separate evaluations. It also had the fewest tasks that vary between trials (21, against 23–28). This was noticed after the fact, so I re-measured it once (phase D, below).
  - No citation failures this time (only 3 generations, so the attempt window never dropped one).

- 2026-12-10: **Re-measures of each climb's best rejected child** (search, k = 5, `experience/_replication/`, $0.48):
  - bug_fix gen 1 (pycheck): 0.701, per-task sd 0.157, 24 tasks vary (first run: 0.725, 0.112, 21). The sd is below the seed's 5-run range (0.180–0.199) both times, but the first run overstated the drop. A small consistency effect, post hoc, not established.
  - wq gen 1 (protocol): 0.360 (first run 0.393). Two-run mean 0.377 against the seed's 7-measurement mean 0.309 (max 0.333). That's +0.07, right at the MDE (0.073). The first score carried winner's-curse luck. A small gain is plausible but not shown.
  - Week 8 table and write-up: `docs/findings.md`. No cross-suite held-out: both climbs ended on the seed, so there is nothing to test for specialization.
- 2026-12-10: **Plan status.** Weeks 2–3 (baseline, team designs) and weeks 6–8 (experiments, failure modes, refinement, comparison) are done within the $20 cap. To strengthen the climb claims, the next experiment would be more generations or k = 10 on wq. That needs more budget.

## Data contract additions (for the console), 2026-12-08

All additions; every key listed under "Data contract with the console session" is unchanged. Paths are relative to the run dir `experience/<experiment>/<run-id>/`.

1. **`overseer/gen-NNN/proposal.json`** (and `gen-NNN-<scope>/`) gains:
   - `session_id`: string | null (Claude Code session UUID)
   - `duration_s`: number | null (the session's `duration_ms` / 1000)
   - `num_turns`: integer | null
   - `usage`: object | null; null when the overseer runs no session (null overseer). Keys, each number | null: `input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `num_turns`, `duration_ms`, `duration_api_ms`, `total_cost_usd`. When claude timed out, never started or printed no result object, `usage` is `{}` and the other session keys are null.
   - `transcript`: `"transcript.jsonl"` | null (file name relative to this record dir)
2. **`overseer/gen-NNN/transcript.jsonl`**: verbatim copy of the headless session's JSONL transcript (Claude Code's own format, one event per line). Present only when found.
3. **`overseer/gen-NNN/transcript.MISSING`**: plain text, one line, the reason there is no transcript (e.g. `overseer 'null' reports no session`, `no transcript for session <id> under <dir>`, `claude printed no result object ...`). Exactly one of 2 and 3 exists per proposal record.
4. **`candidates/<id>/diff_vs_parent.patch`**: unified diff (`--- a/<path>` / `+++ b/<path>`, `/dev/null` for added or removed files, `Binary files ... differ` for non-text) of the child's content files against its parent's. Only children; the seed has none. Written once, when the snapshot is first made. Not part of the candidate id.
5. **`run_meta.json`** gains (and now changes during the run):
   - `spent_usd`: number, rewritten after every evaluation, every proposal and each generation's start and end (was: only at the end)
   - `updated_at`: ISO-8601 UTC string | null, time of the last rewrite
   - `generation_times`: list of `{"generation": int, "started_at": ISO string, "ended_at": ISO string | null}`, one per generation started; `ended_at` null while it runs
   - Written via temp file + rename (`.run_meta.json.tmp` → `run_meta.json`), so no half-written reads; the same now holds for `proposal.json`, `summary.json` and every other `_write_json` file of the loop. `generations.jsonl` and `events.jsonl` are append-only.
6. **`generations.jsonl`** rows gain `generation_started_at` and `generation_ended_at` (ISO strings; same for every row of one generation).
7. **`events.jsonl`** (new, append-only, one JSON object per line, each line written and closed at once). Every line: `ts` (ISO-8601 UTC), `kind`, `generation` (int | null). Payload by kind:
   - `run_start`: `run_id`, `seed_id`, `arm` (generation null)
   - `generation_start`: `incumbent_id`, `incumbent_score`, `scopes` (list of strings, empty without scopes)
   - `proposal_done`: `scope`, `record` (`"overseer/gen-NNN[-scope]"`), `status` (row status), `child_id`, `cost_usd`, `error`
   - `eval_start`: `scope`, `split`, `candidate_id`, `eval_dir` (run-relative, e.g. `evals/gen-001`, `heldout/seed`), `n_tasks`, `trials_per_task` (generation null for held-out)
   - `eval_done`: `scope`, `split`, `candidate_id`, `eval_dir`, `selection_score`, `measured_mean`, `n_trials`, `cost_usd`
   - `decision`: `scope`, `status`, `child_id`, `child_selection_score`, `promoted`, `reason` (one per proposal, at generation end)
   - `heldout_done`: `label` (`seed` | `final`), `candidate_id`, `selection_score`, `measured_mean` (generation null)
   - `run_end`: `stopped_reason`, `final_id`, `spent_usd`
   - `error`: `error` (repr), `spent_usd` (last line of a failed run; a SIGKILLed run has neither `run_end` nor `error`)
8. **`crosssuite/<suite>/`** (written by `hive eval CONFIG --candidate DIR --suite SUITE [--split heldout] --into RUN_DIR`, never by the loop): `report.json` (an ordinary EvalReport: `candidate_id`, `suite`, `split`, scores, tasks), `execution.json` (the backend record, as `hive eval` writes), `trials/<task>/<n>/`. Refuses to overwrite an existing `crosssuite/<suite>/`; `RUN_DIR` must contain `run_meta.json`. The other suite runs with its default settings; model, trials and backend come from CONFIG.

## Decisions (Morgan, 2026-12-07)

- **Runs on the laptop, kept awake with `caffeinate`,** not the Hub. The images and the console are here, and moving would cost about an hour of setup. The rule that long jobs go to the Hub is waived for these runs.
- **Total OpenAI cap: $20** across calibration, noise, climbs and team baselines. The overseer runs on the Claude subscription, and its dollar figures are client-side estimates that don't count against this cap. Each experiment's `[loop] max_usd` mixes both, so it is not the ledger for this cap. The ledger is the sum of trial `usage.cost_usd`, tracked below.
- **The findings report for the final write-up is Markdown in the repo,** at `docs/findings.md`.
- **Pi teams:** a call cap of 150 for every arm (after the seed noise run confirms the single agent never hits it). Team arms run on `bug_fix` first. The self-decomposing team is included. Details are in [pi-team-topologies.md](pi-team-topologies.md).

## OpenAI spend ledger (cap $20)

| Date | Run | Spend |
|---|---|---|
| 2026-12-07 | smoke `pi-exact-answer` eval ×2 | $0.0012 |
| 2026-12-07 | calibration, 3 suites × search × k=3 | $0.384 |
| 2026-12-07 | calibration, python_functions + bug_fix × validation + held-out × k=3 | $0.121 |
| 2026-12-07 | `hive noise` workspace_questions, 5 runs × 90 trials | $0.905 |
| 2026-12-07 | overseer smoke (exact_answer, 1 generation, k = 1) | $0.003 (the overseer's own ~$0.11 is a subscription estimate) |
| 2026-12-07 | calibration round 1 (rewritten code suites, all splits, k = 3) | $0.443 |
| 2026-12-07 | `hive noise` workspace_questions re-run (fixed fixture) | $0.933 |
| 2026-12-07 | calibration round 2 (`_calibration3`) | ~$0.43 |
| 2026-12-08 | partial noise k=5 (died with Docker; 234 trials) | $0.415 |
| 2026-12-08 | team smoke, manager-worker, bug_fix validation × 1 | $0.021 |
| 2026-12-08 | noise relaunch that died on the full disk | ~$1.25 |
| 2026-12-08 | strict team smoke, bug_fix validation × 1 | $0.017 |
| 2026-12-08 | k = 5 noise (three suites, one bug_fix retry), seed latency reference, five bug_fix team arms | $6.83 |
| | **Running total** (sum of every `outcome.json` under `experience/`, before the climbs) | **$11.96 of $20** |
| 2026-12-08 | workspace_questions climb, overseer + null, 5 generations | $3.79 |
| 2026-12-09 | bug_fix climb, overseer + null, 3 generations | $2.13 |
| | **Running total after both climbs** | **$17.89 of $20** |
| 2026-12-10 | re-measure of each climb's best child (phase D) | $0.48 |
| | **Running total** | **$18.37 of $20** |

**Counting error, found 2026-12-09.** `spend.py` summed every `outcome.json` under `experience/`, including the copies of the incumbent's trials that each overseer brief carries (`overseer/gen-NNN/workspace/context/evidence/`). It reported the wq climb as $5.37 and the total as $17.32, when they were $3.79 and $15.75. It now skips `overseer/` paths. On that wrong figure Morgan cut the bug_fix climb to 3 generations. When the corrected number reached Morgan, they chose to restart it with 5, but the 3-generation climb had already finished, and a fresh 5-generation run (~$3–3.5) no longer fit under the cap. Earlier ledger rows are unaffected (no overseer briefs existed before the climbs).

## Current state and next steps (resume here)

Written 2026-12-07 before a context compaction.

**Worktrees** (all under `~/Development/Fall_27_Class/`):
- `CS 4701`: the main tree, on branch `run-console` (the console session's work, unpushed). **Don't run from it or commit there.**
- `hive-dev`, branch `run-data-tracking`: the Pi team build (spec steps 1–11, run by the workflow `pi-teams-build`, wf_441d2757-cfa) plus these task logs and `docs/findings.md`.
- `hive-suites`, branch `harder-suites`: the rewritten code suites (fde55a9) and the `.gitignore` fixture fix (513c054).
- `hive-runs`, branch `runs`: where real runs execute. It holds 8f2ba84 + the fixture fix + a call cap of 150 on the workspace arms. Runs write to `CS 4701/experience/`.

**Next steps, in order:**
1. ~~Team build~~ **Done 2026-12-07:** spec steps 1–11 are on `run-data-tracking` (19 commits since 8f2ba84). Each step had an independent review, all `ok`. Reviewers' non-blocking notes are in the workflow journal wf_441d2757-cfa and in the spec's progress log. The adversarial review found 9 real defects, all fixed with tests in 69df045. Observed (my own re-run): `uv run pytest -q` 2562 passed, 1 failed. The failure is the known `server_build_wirefmt_version` fixture test, fixed on `harder-suites` and resolved by the merge. One timing flake was reported by the build. A note to act on: a Pi process with no `HIVE_AGENT` sends the literal label `HIVE_AGENT`, so per-agent tables must treat that label as unattributed (check whether step 7 did).
2. ~~Fix the gateway upstream timeout bug, test first.~~ **Done 2026-12-08** (1bded9b).
3. ~~Merge `harder-suites` and `run-data-tracking` into one branch; set k = 5 and the 150 call cap on every arm of every suite.~~ **Done 2026-12-08** on branch `integration` (6bd802d, f590a5b). Still open: merge `run-console`, and move `hive-runs` onto `integration`.
4. ~~Close the remaining data gaps for the console~~ **Done 2026-12-08** (see the data contract additions below; still to announce to the console session): the overseer transcript and its usage (tokens, turns, duration, session id) in `overseer/gen-NNN/`; a diff against the parent per candidate; live `spent_usd`; generation start and end times; `hive eval --suite` cross-suite mode writing `crosssuite/<suite>/`. Tell the console session (`cs-4701-b5`) the exact files and keys before merging.
5. (Running in phase A, 2026-12-08.) Measure noise at k = 5: workspace_questions, then python_functions and bug_fix (set `promotion_margin` from it).
6. The climbs: overseer and null arms per suite (workspace_questions first), 5 generations.
7. Fixed team arms on `bug_fix` (manager-worker, hierarchical, peer, self-decomposing), `generations = 0`, with a noise run per arm.
8. Week 8: compare seed vs. fixed teams vs. climbed harness on reward, cost, latency (controller wall clock) and consistency. Cross-suite held-out for the specialization claim. Write it all up in `docs/findings.md`.

**Decisions in force:** $20 OpenAI cap (ledger above); runs on the laptop with `caffeinate`; findings in `docs/findings.md`; call cap 150 for every arm; team arms on `bug_fix` first; the self-decomposing team included; k = 5 for the climbs. Push to `main` only with Morgan's explicit OK.

## Open questions

- None open.
