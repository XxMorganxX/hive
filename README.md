# HIVE

Self-improving agent harnesses (Cornell CS 4701).

An agent runs a suite of tasks, and the suite grades it. An **overseer** (Claude Code, headless) then reads three things and proposes an edited harness:
- the current candidate config;
- the evaluation metric;
- the suite description, along with the raw traces.

A trusted controller keeps the edit only if the score says it is better.

- **Start here:** [docs/FOUNDING_PRINCIPLES.md](docs/FOUNDING_PRINCIPLES.md) covers the principles, the framework decision, the plug-in contracts and the loop.
- **Evidence:** [docs/research/](docs/research/) holds the framework evaluations and the related work.
- **Working logs:** [tasks/](tasks/).

## Quickstart

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q                                        # the default suite: no network, no model calls, no Docker
uv run hive run experiments/dryrun-exact-answer.toml    # the full loop with a scripted agent: $0
uv run hive run experiments/dryrun-python-functions.toml
uv run hive run experiments/dryrun-bug-fix.toml
uv run hive run experiments/dryrun-workspace-questions.toml
```

Runs land in `experience/<experiment>/<run-id>/`, which is gitignored. Its layout is in the principles doc §6.1.

### Real runs (cost money)

```bash
uv run hive eval experiments/pi-exact-answer.toml       # score the stock Pi seed once
uv run hive run  experiments/pi-exact-answer.toml       # seed → overseer generations → held-out
```

These need:
- **`OPENAI_API_KEY`** in the environment of `hive`. The controller's model gateway holds it. Every framework's trials reach the model only through the gateway, with a per-trial token, and never see the key.
- **The framework:**
  - **Pi 0.75.3** on `PATH` (`pi --version`);
  - **Deep Agents / Strands:** their pinned venvs, built with `scripts/setup-framework-venvs.sh` (they go to `.venvs/`).
- **Claude Code** on `PATH`, logged in. It is the overseer.
- **Docker** (Docker Desktop on macOS) and the trial images. The real-run experiments set `[execution] backend = "docker"`.

### Measure the noise floor first

```bash
uv run hive noise experiments/pi-exact-answer.toml --runs 5   # the seed, unchanged, 5 times on search
```

Before any search, score the seed several times and see how far its score moves on identical reruns (P1). `hive noise` runs the same evaluation as `hive eval` N times (N ≥ 3) and writes `experience/<experiment>/noise-<timestamp>/noise.json`. The file holds:
- every run's selection score, their mean and sample standard deviation (sd);
- the **minimum detectable effect**, `MDE = 1.96 × √2 × sd`: the smallest child-vs-incumbent difference that noise alone exceeds only 5% of the time;
- the **suggested margin**, the MDE floored at one score step, `1 / (search tasks × trials per task)`;
- the per-task flip rate (tasks whose trials don't all agree), which says whether more trials per task would help;
- the settings that change scores (agent settings such as a timeout, suite settings, the per-trial model-call limit), the cost and where the trials ran.

It ends by printing the suggested `promotion_margin`. Set it in the experiment file yourself: the toml stays the single source of the margin, and `noise.json` is the evidence for it. The MDE is rough from few runs (about ±50% at 3, ±35% at 5), covers one comparison rather than a loop's many (the null arm measures those), and assumes every candidate is as noisy as the seed.

**Why the floor.** A few runs can all land on the same score by chance. That gives sd 0 and MDE 0, and a margin of 0 lets any gain promote. One score step is how far the score moves when a single trial flips from 0 to 1, and a handful of identical runs doesn't rule that out, so the suggestion never goes below it. The raw sd and MDE stay in the record as measured. Suites with fractional rewards (`bug_fix` scores the share of hidden tests passed) keep the floor at one whole step: a partial-credit trial can still swing from 0 to 1 on a re-run. The cost is that a real gain worth less than one trial's full reward can't clear the suggested margin; more trials per task shrink the step.

**The dollar cap.** The runs share the experiment's `[loop] max_usd`, under the loop's rule: a run expected to push the spend past the cap (priced as the dearest run so far) is not started. `hive noise` then stops cleanly and records the runs that fit, with `runs_requested` and `stopped_reason = "budget"`. If fewer than 3 finished it writes no record and exits with an error that says how many did.

`hive run` warns, without stopping, when the experiment's directory under `output_dir` has no noise record for its suite, model, thinking level and trials per task, when `promotion_margin` is below the record's suggested margin, or when the record measured a different seed, ran on another backend or under other score settings. Records written before the floor existed (schema version 1) don't count.

### Isolated trials (Docker)

```bash
scripts/build-images.sh            # pulls the pinned Python base; builds hive-pi, hive-deepagents, hive-strands
uv run pytest -m docker            # the container tests: no model calls, nothing leaves the machine
```

With `backend = "docker"`, each trial runs in its own container:
- **It sees only** its workdir and trace dir (read-write) and the files its adapter passes (read-only): no repository, no suite data, no hidden tests, no home directory. It runs as your user, never root, on a read-only root filesystem.
- **Its only network path is the model gateway,** through a per-trial relay sidecar on an `--internal` network. External DNS and every other destination fail. HTTP(S) requests through the proxy variables are refused and recorded on the trial (`egress.json`, counted in the report and `summary.json`); a raw socket is blocked but not recorded.
- **`python_functions` and `bug_fix` grade** in a separate no-network verifier container, the only place their hidden cases are mounted.
- **A timeout** stops the container itself.

`run_meta.json` records the backend and every image id. Re-run `scripts/build-images.sh` after changing a Dockerfile, `docker/pi/package-lock.json` or a framework's `requirements.txt`: trials refuse a stale image. The dry runs stay on `backend = "host"` and need no Docker. A real agent on the host backend logs a warning, and its run is labelled unisolated.

The same experiment runs on any framework: `experiments/{pi,deepagents,strands}-exact-answer.toml` differ only in the seed and the `[agent]` settings.

Every tunable lives in the experiment file, including the model, trials per task, generations, promotion margin, dollar cap and overseer model. Change the file, not the code.

`[overseer]` also holds four keys that belong to the controller, not to the overseer plug-in:

| Key | Default | What it does |
|---|---|---|
| `attempt_evidence_generations` | `2` | The brief carries the children of this many recent generations, promoted and rejected, each with its diff against its parent, both reports and its traces (`context/attempts/`). `0` gives the incumbent's evidence alone. |
| `attempt_evidence_max_bytes` | `50_000_000` | A cap on those children's copied traces, filled newest first. Diffs and reports always go in. |
| `require_citations` | `true` | A changed child whose `RATIONALE.md` "Observed" part cites no existing path under `context/evidence/` or `context/attempts/` is rejected as `unjustified`, unscored. |
| `scopes` | `[]` | One proposal per listed scope per generation, each with its own remit (`hive/overseers/claude_code/scopes/<scope>.md`: `topology`, `single_agent`). The best child that clears the bar is promoted. `[]` keeps one unscoped proposal. A null-control arm must run with the same list. |

### Watch a run: the run console

```bash
uv run hive console --open        # serves http://localhost:8765/ over ./experience
uv run hive console --experience path/to/experience --port 9000
```

A local, view-only page that reads `experience/` and never writes. `/` lists the runs. Each run's page shows its climb: the incumbent's search score by generation, every child against the bar it had to clear, and the null-control arm's re-measured score beside it. The null run is matched automatically (same seed, suite, model and trials per task, closest start time), and a menu switches to another. Next to the chart are the spend so far, the live evaluation trial by trial, and whether the margin covers the noise floor. Below it is every proposal with its rationale and selection reason. While a run is going the page refreshes every few seconds. Design and decisions: [tasks/run-console.md](tasks/run-console.md).

## Plugging something in

Each role has one contract in [`hive/contracts.py`](hive/contracts.py). A new implementation is one class. Name it in a config, either by a built-in short name from [`hive/registry.py`](hive/registry.py) or by an import path such as `my_package.module:MyClass`. The controller does not change. An agent adapter's `name` attribute must equal the string candidates use (`agent = "my_package.module:MyAdapter"`), and the registry checks it.

| Role | Implement | Selected by | Built-ins |
|---|---|---|---|
| Agent framework | `AgentAdapter` (validate, build → `Agent`, describe_valves, extension_spec) | the candidate's `candidate.toml`: `agent = "..."` | `pi`, `deepagents`, `strands`, `scripted` (test double) |
| Evaluation suite | `Suite` (describe, metric, tasks, grade) | the experiment's `[suite] name` | `exact_answer` (smoke test), `python_functions`, `bug_fix`, `workspace_questions` |
| Overseer | `Overseer` (propose from an `OverseerBrief`) | the experiment's `[overseer] kind` | `claude_code`, `null` (noise control) |

**Swapping suites** is a one-line change in the experiment file. For example, `experiments/pi-python-functions.toml`, `pi-bug-fix.toml` and `pi-workspace-questions.toml` differ only in the experiment name and `[suite] name`. Each has a null-control twin (`pi-<suite>-null.toml`) that differs only in the name and `[overseer] kind`, so the two arms of a climb share every other setting.

**The suites.** `exact_answer` is a smoke test: short self-contained questions. The three climb suites are each one directory per task, so a task is added by adding a directory, and each has an `AUTHORING.md` with the format and the one command that checks a task (`uv run python scripts/check-suite-tasks.py <suite> [task-id ...]`):
- `python_functions` (`hive/suites/python_functions/`): implement a function to a written specification, graded by hidden cases;
- `bug_fix` (`hive/suites/bug_fix/`): find and fix a planted bug in a small program from a symptom described in words, graded by hidden cases through the same verifier;
- `workspace_questions` (`hive/suites/workspace_questions/`): answer a question by combining several fixture files (logs, CSVs, configs, notes), graded by the same normalized exact match as `exact_answer`.

```bash
uv run hive validate harnesses/pi-baseline   # check a candidate against its adapter
```

## Status

The scaffold runs end to end. Deliberately deferred work, each tied to a principle, is listed in [tasks/scaffold-contracts-and-loop.md](tasks/scaffold-contracts-and-loop.md):
- multi-agent topology;
- lower-bound selection.

The noise-floor run is in: `hive noise` (above).

Trials run in containers with egress limited to the model gateway ([tasks/container-isolation.md](tasks/container-isolation.md)). Don't trust headline numbers from a run labelled unisolated.

Improvements to the loop drawn from the Harness² paper are logged in [tasks/harness2-adoptions.md](tasks/harness2-adoptions.md). All four are in:
- container isolation, with egress limited to the gateway ([tasks/container-isolation.md](tasks/container-isolation.md));
- giving the overseer the traces of earlier children;
- trace-cited rationales;
- an option for scoped multi-proposal generations.
