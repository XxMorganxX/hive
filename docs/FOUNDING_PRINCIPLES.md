# HIVE: Founding Principles

**Status:** v0.1 draft, 2026-10-19. This is the constitution for the codebase. Change it on purpose, in its own commit, and log why in `tasks/`.

**Sources:** the project proposal and the research notes in [`docs/research/`](research/). Each principle links to the evidence behind it.

---

## 1. What HIVE is

HIVE is a loop that improves agent harnesses while the model stays fixed.

1. A **harness** (prompts, tools, extensions, multi-agent topology) runs a **suite** of tasks.
2. An **evaluator** turns each run into a score and a trace.
3. An **overseer** agent (Claude Code, headless) reads the scores and the raw traces and proposes edited harnesses.
4. A trusted **controller** checks each proposal, scores it, and keeps it only if it is better beyond noise.

**Research question (from the proposal):** can an evaluator-guided optimizer improve the topology and coordination rules of a Pi-based multi-agent coding system, compared with single-agent Pi and fixed multi-agent baselines (hierarchical, peer-to-peer, manager-worker)?

The bet behind it is the Mismanaged Geniuses Hypothesis. Models are already capable enough, and the bottleneck is how we decompose work and feed them context. The harness is the lever. ([MGH](https://alexzhang13.github.io/blog/2026/mgh/), [Meta-Harness](https://arxiv.org/abs/2603.28052))

## 2. Vocabulary

Use these words in code and docs with exactly these meanings.

| Term | Meaning |
|---|---|
| **Framework** | The agent runtime a harness is built on: Pi, Deep Agents, Strands. |
| **Harness** | Everything around the model that shapes behavior: prompts, tools, extensions/middleware, context management, topology. Not the model. |
| **Harness spec** | A directory that fully describes one harness. It is content-hashed, and that hash is the **candidate id**. |
| **Candidate** | One harness spec under evaluation, plus its lineage (parents, origin, rationale). |
| **Seed** | The starting candidate for a search. Usually the stock single-agent baseline. |
| **Adapter** | The only code that knows a framework's native format. It validates a candidate and builds it into a runnable agent behind the `Agent` contract. |
| **Topology** | The roles in a multi-agent harness, who can talk to whom, and the coordination rules. A first-class part of the harness spec. |
| **Valve** | One editable aspect of a harness that the overseer may change (a prompt section, a hook, a role, a fan-out limit). |
| **Suite** | A set of tasks for one use case, plus its scoring rule. A suite is split into **search**, **validation** and **held-out** sets. |
| **Task** | One unit of evaluation: an instruction plus optional workspace files. The suite that owns the task holds its grader, and the agent never sees answers or hidden tests. |
| **Trial** | One run of one candidate on one task. A task is run **k** times. |
| **Outcome** | The scored result of a task for one candidate: status, reward, cost, tokens, trace pointer. |
| **Experience store** | The append-only directory the overseer reads: every candidate's spec, scores and raw traces. |
| **Overseer** | The agent that proposes improved candidates: Claude Code, run headless. Also called the optimizer or proposer. It gets the current candidate config, the evaluation metric and the suite description, and edits an isolated copy of the candidate. |
| **Controller** | Trusted code that validates, schedules, scores and selects. It is never edited by the overseer. |

## 3. Principles

Each principle has a rule and the reason for it. The reasons come from the Meta-Harness paper, the framework and Harbor docs, and basic statistics.

### P1. Measure the noise before you optimize

**Rule:** before any search, run the seed k times on the search set and record the noise floor: the standard deviation of one candidate's score, and the minimum detectable effect (MDE). Do not claim any improvement smaller than the MDE.

**Why:** agent runs are stochastic.
- With one trial per task, the same harness scores differently on identical reruns. On a few dozen tasks the swing is several tasks.
- A loop that keeps the best of many noisy candidates sees its running maximum rise by chance alone (the winner's curse).
- A search-set gain smaller than the noise floor can't be told apart from luck.

### P2. The evaluator is the product

**Rule:** the controller, the graders and the statistics get the most care in the codebase. Any change to them is a deliberate experiment change and is versioned. A grader is trusted only after it passes three checks: the reference solution scores 1.0, a no-op scores 0.0, and repeated judge samples agree.

**Why:** score bugs are invisible from the scores.
- A misconfigured judge, or an infrastructure failure counted as a task failure, shifts every number the same way.
- The overseer will then faithfully climb the wrong hill.

### P3. The model is frozen; the harness is the variable

**Rule:** inside one experiment, the provider, the model id and its parameters (including the reasoning-effort level, `[model] thinking`) are fixed and recorded. The overseer may not change them. The agent adapter checks which model every response actually came from, and a mismatch errors the trial (`model_mismatch`). Comparing models is a separate experiment with its own seed.

**Why:** otherwise we can't tell a harness gain from a model gain, and the research question is about harnesses. More reasoning effort buys accuracy with spend, so it counts as a model change, not a harness change.

### P4. A harness is data

**Rule:** a candidate is a directory: a manifest plus framework-native files. Its id is the content hash. The loop never interprets what a valve means. It hashes, builds, runs and reads back outcomes. Only the adapter understands the files.

**Why:** content addressing makes it easy to deduplicate, diff and resume candidates, and one loop can drive any framework. A re-proposed candidate is never paid for twice.

### P5. Three swap boundaries, and HIVE owns them

**Rule:**
- Every role that can be swapped has one small contract in `hive/contracts.py`:
  - **`AgentAdapter` / `Agent`:** frameworks (Pi, Strands, Deep Agents, …).
  - **`Suite`:** evaluation use cases.
  - **`Overseer`:** the improvement strategy (Claude Code, a null control, …).
- Implementations are chosen by name through one registry. The experiment config names the suite and the overseer. The candidate's own manifest (`agent = "..."`) names its agent adapter.
- Framework-specific code stays inside its adapter, and nothing outside an adapter imports a framework.
- Harbor plugs in **behind** these contracts: as a `Suite` that runs Harbor datasets in Docker, and as an execution backend for agents.

**Why:**
- Evaluation tasks must be abstract and universal. A 10-line exact-answer check and a Terminal-Bench container task should both satisfy the same suite contract.
- Harbor's `BaseAgent` is execution-shaped. It would tie every suite to containers and every task to Harbor's directory layout.
- Keeping Harbor as an implementation keeps everything it offers (sandboxing, the dataset registry, ATIF traces, built-in Pi/Strands/LangGraph agents) without making it the definition of a task. ([harbor](research/harbor-and-meta-harness.md))

### P6. Traces are raw, complete, and never scored

**Rule:**
- Every trial keeps its full native trace (Pi session JSONL plus the event stream) and an ATIF `trajectory.json`.
- In multi-agent runs, **every child agent's trace is kept** and linked to its parent.
- A missing trace becomes an explicit `.MISSING` marker, never silence.
- Traces feed the overseer. They never feed the score.

**Why:**
- The Meta-Harness ablation: raw traces scored 50.0 median accuracy, against 34.9 for scores plus summaries. The overseer needs the evidence, not a précis of it.
- Pi's reference subagent extension drops child traces by default (`--no-session`). For topology research, that's the data we care about most. ([harbor](research/harbor-and-meta-harness.md), [pi-harness](research/pi-harness.md))

### P7. Splits are walls

**Rule:**
- Every suite has disjoint **search**, **validation** and **held-out** sets. The controller asserts the sets don't overlap before spending anything.
- Held-out results never enter an overseer brief or workspace; they are stored apart from search evaluations.
- The held-out set is scored once per experiment, at the end.
- **Trials run in containers whose only network path is the model gateway.** With `[execution] backend = "docker"`, which every real-run experiment sets, each trial gets its own container on its own internal network. It sees only its workdir, its trace dir and the files its adapter passes explicitly: no repository, no suite data, no hidden tests, no user home. A denied egress attempt is recorded on the trial and counted in the report, not errored. A run on the host backend is labelled unisolated in `run_meta.json` and `summary.json`. ([hive/sandbox](../hive/sandbox/__init__.py), [tasks/container-isolation.md](../tasks/container-isolation.md))
- **A grader that runs agent-written code runs it in a separate verifier container** with no network (`environment_mode="separate"`). It is the only place the hidden tests are mounted.

**Why:**
- The Meta-Harness paper's Terminal-Bench-2 result used the same tasks for search and test.
- A follow-up paper (RRSI) shows that evolved harnesses overfit.
- A verifier that shares the agent's container can be tampered with. ([harbor](research/harbor-and-meta-harness.md))
- An agent with open network access will find grading material. In a Harness² validation run, an executor downloaded the benchmark's grading rubric unprompted. ([harness2](research/harness2.md))

### P8. Errors are not failures

**Rule:**
- Every trial is either `scored` (it has a reward) or `errored`. An errored trial carries an error class: `agent_error`, `timeout`, `provider_error`, `quota`, `harness_load_error`, `extension_error`, `model_mismatch`, `grader_error` or `workspace_error`.
- The reported `measured_mean` leaves errored trials out.
- **Selection** still uses all requested tasks as the denominator, so a candidate can't improve its rank by pushing hard tasks into "errored".
- Never trust an exit code. Count completed trials. Pi's JSON mode doesn't signal failure through its exit code, so parse `stopReason`.

**Why:**
- Quotas, timeouts and out-of-memory kills belong to the infrastructure, not the harness. Counting them as failures punishes a candidate for bad luck.
- Leaving them out of the selection denominator would reward a candidate for failing loudly. ([pi-harness](research/pi-harness.md))

### P9. Selection is conservative

**Rule:**
- Score each task as its **mean reward over k trials**, never pass@k.
- Rank candidates conservatively. In the scaffold, rank by `selection_score` (errored trials count as 0) plus a fixed promotion margin. Next: the 95% lower bound over tasks × k.
- A child is promoted only if it beats the incumbent by more than the promotion margin, and never if it scores below the seed.
- Accuracy comes first. Cost only breaks ties among statistically tied candidates.
- Every search also runs a **null-overseer control**: the same loop with no edits.

**Why:**
- pass@k pushes flaky tasks to the ceiling and hides variance.
- A lower bound penalizes candidates measured on too few trials.
- The null control shows directly how much "improvement" the selection rule produces from pure noise.

### P10. The overseer reads everything and writes one thing

**Rule:**
- The overseer runs headless in a scratch workspace. It reads a copy of the evidence and edits an isolated copy of the candidate. The controller harvests only that copy and a rationale.
- Each proposed candidate makes **one isolated change** and contains no task names, ids or answers.
- Each one carries a rationale: "observed …; changed …; expected to transfer because …".
- The controller validates (schema, typecheck, a real load check), runs a smoke test, then scores.
- The overseer never touches the controller, the graders or the suites.
- **The brief carries recent children, promoted or rejected,** so the overseer sees what its earlier edits did. For the last `[overseer] attempt_evidence_generations` generations (default 2) it holds each evaluated child's diff against its parent, the child's and the parent's search reports, and the child's traces. Parent and child ran under matched conditions (same tasks, k, model and gateway rules). Only search evaluations qualify, and the controller asserts it before copying (P7). The traces share a byte cap (`attempt_evidence_max_bytes`), which is filled newest first.
- **The rationale must cite evidence.** "Observed" names at least one existing path under `context/evidence/` or `context/attempts/`. The controller checks every citation in the archived workspace before any spend: it must exist and stay inside `context/`. Without a valid one, the proposal is rejected as `unjustified`. The cited task ids go into the generation row. The check is mechanical and shows only that the path exists, not that it is relevant. `require_citations = false` turns it off, for an arm with no traces to cite. The null control is exempt.
- **Every name a candidate's prompts give an extension or skill must ship.** Each adapter's `validate()` rejects a Markdown file that names an `extensions/...` or `skills/...` path missing from the candidate.

  ([tasks/harness2-adoptions.md](../tasks/harness2-adoptions.md) §1, §3)

**Why:**
- With one change per candidate, credit goes to the right valve.
- The proposer is the part most likely to reward-hack, so it gets the narrowest write access.
- The Meta-Harness paper uses this shape: the proposer reads a filesystem of prior candidates and writes new ones, and evaluation runs outside it. ([harbor](research/harbor-and-meta-harness.md))
- In Harness², editing without behavioral contrasts (no reference, no probes) fell below the base harness. The editor rule there is "every edit must trace to a moment in a trajectory." ([harness2](research/harness2.md))
- A citation check with no model in it costs nothing and adds no variance (P2). It is a floor and an audit trail, not proof.

### P11. The search space is written down, and topology is in it

**Rule:**
- Each agent adapter publishes a `describe_valves()` text that lists every valve the overseer may edit. That text goes into the overseer brief verbatim, and changes to it are versioned like code.
- Topology valves (roles, delegation edges, fan-out, depth, coordination rules) are listed first.
- The controller enforces **valve diversity** across generations, so the overseer can't keep circling one idea.
- **Option: `[overseer] scopes`** gives N independent proposals per generation, one per scope. Each has its own remit text, a file next to the overseer's prompt (`topology`, `single_agent`), and its own workspace, and none sees the others. The default `[]` keeps one unscoped proposal.
  - Identical children are scored once (P4).
  - Each child is judged against the same incumbent and seed, and the best one that clears the margin is promoted.
  - The margin stays fixed for now, so the best of N is inflated by noise (the winner's curse). The null control must run with the same N, which measures that inflation instead of hiding it.
  - Scopes give only coarse diversity. Valve tracking within a scope is still to come. ([tasks/harness2-adoptions.md](../tasks/harness2-adoptions.md) §2)

**Why:**
- A coding-agent proposer explores what it's told exists. Left alone, it tends to keep refining the first idea that worked.
- The Meta-Harness paper's lessons (one mechanism per candidate; additive changes beat rewrites) assume the proposer knows the menu.
- Topology, HIVE's research axis, is the least obvious valve, so it's listed first. ([harbor](research/harbor-and-meta-harness.md))
- Harness²'s largest ablation was scoping: two editors with distinct remits beat two generic ones. ([harness2](research/harness2.md))

### P12. Budget is a first-class constraint

**Rule:**
- Every run has a dollar cap. Each evaluation is priced from the seed's measured cost per trial, and work that wouldn't fit under the cap isn't started.
- Every result reports reward **and** cost (dollars, tokens, wall-clock), and the frontier is plotted as reward against cost.
- Multi-agent runs also report tokens per agent call, so we can tell gains from context isolation apart from gains from simply spending more.

**Why:**
- Agent evaluation is expensive. The Meta-Harness paper reports about $500 per iteration on full Terminal-Bench 2.
- Multi-agent topologies multiply tokens, so a topology can look better just by spending more. ([harbor](research/harbor-and-meta-harness.md))

### P13. Every run can be reproduced

**Rule:**
- Pin exact versions of the framework (Pi, Deep Agents), Harbor and the model id. Pi is pinned at the installed 0.75.3, with `[agent] pi_version` checked at build. Upgrading to 1.3.x is a deliberate change that means re-verifying the adapter against Pi's source.
- Run Pi against a per-run agent dir. Its `settings.json` is a locked block (retry, transport, thinking budgets, the experiment's model) with the candidate's allowlisted keys merged in. Its `models.json` points the provider at the model gateway with the trial's token, and it holds no `auth.json`. That way neither the user's global Pi config nor a refreshed model catalog can change between runs. `--offline` skips startup network calls.
- Every run writes a `run_meta.json` with versions, the candidate id, the suite split, k, seeds and cost, written even when the run crashes.
- Resuming a run reloads paid evaluations by candidate id.

**Why:** Pi shipped about 50 breaking-change sections in 10 months, and Deep Agents breaks on minor releases. Without pins, a candidate's score changes underneath it. ([pi-harness](research/pi-harness.md), [deep agents](research/langchain-deep-agents.md))

### P14. Pick suites with headroom

**Rule:** choose the suite and model pair so the seed scores roughly 30–70%. Avoid suites where the seed is near 0% or near 100%.

**Why:** near the ceiling or the floor, a real improvement can't move the score enough to clear the noise floor. The experiment would be uninformative however good the overseer is.

## 4. Framework decision

**Pi is the primary framework.** A second framework comes in after the Pi loop runs end to end. Its only job is to prove the interface is portable.

| | **Pi** (`@earendil-works/pi-coding-agent`; pinned 0.75.3, latest researched 1.3.0) | **Deep Agents** (`deepagents` 0.7.28) | **Strands** (`strands-agents` 1.61.1) |
|---|---|---|---|
| Language | TypeScript | Python (JS port exists) | Python (TS SDK exists) |
| License | MIT | MIT | Apache-2.0 |
| Valve surface | Widest: SYSTEM/AGENTS.md, skills, settings, about 30 extension hooks (context transforms, tool gating, loop continuation, compaction) | Prompt, model profile (YAML), subagent defs, skills, middleware | Prompt, tools, skills, hooks, middleware, conversation managers |
| Valves as files vs. code | Files plus TypeScript that loads without a build step | Mostly declarative, middleware is code | Mostly Python code |
| Multi-agent | DIY: a reference subagent extension spawns child `pi` processes | Manager-worker built in (`task` tool); anything else is LangGraph code | Richest: agents-as-tools, Graph, Swarm, A2A |
| Harbor support | Built-in `pi` agent with ATIF; needs a thin subclass to inject our harness | Through the generic `langgraph` agent; no ATIF | Built-in `strands` agent with a custom factory and ATIF; inner Graph/Swarm turns may be lost |
| Packaged optimizer | None | `examples/better-harness` | Strands Labs `harness-optimizer` |
| Churn | High (about 50 breaking-change sections in 10 months) | High (pre-1.0) | High (weekly minor releases) |

**Why Pi:**
1. The proposal commits to it, and the team knows it.
2. It has the widest valve surface, and most valves are files the overseer can edit without a build.
3. Harbor's Pi adapter emits ATIF natively, so traces come for free.
4. It runs headless (`--mode json`, `--mode rpc`) and records per-message tokens and cost in its session files.

**Pi's costs, and how we handle them:**
- **Multi-agent is DIY.** That's acceptable, because topology is the research variable and we want to own it. HIVE ships its own team runtime (`hive/agents/pi/team/hive-team.ts`, read-only to candidates) instead of the reference subagent extension: it starts each helper as a separate `pi` process on the parent's binary and the locked model, keeps every child's session, and enforces the `team.toml` limits (§5.5).
- **Churn:** pin one exact version for the semester.
- **Untyped extension edits:** run `tsc --noEmit` and a real load check before every scored run.

**Second framework: deferred to week 6.** Default lean is **Strands**, because of its factory hook, its ATIF output and its topology primitives. **Deep Agents** is the alternative if we want to stay with the proposal or reuse `better-harness` as an optimizer baseline. Either way, it plugs in as one adapter, and the controller doesn't change. If it does need to change, the interface is wrong, and we fix the interface.

**The controller and adapters are written in Python,** because Harbor is Python. Pi harness content stays TypeScript and Markdown inside the harness spec.

Full comparisons: [pi-harness](research/pi-harness.md), [langchain-deep-agents](research/langchain-deep-agents.md), [aws-strands](research/aws-strands.md).

## 5. The standard interface

Plugging in a new framework, use case or improvement strategy means writing **one class** and registering it by name. Nothing else changes. `hive/contracts.py` is the source of truth; this section explains it.

```
experiments/<name>.toml ──► registry ──► AgentAdapter      Suite        Overseer
                                             │               │              │
controller (trusted)                         ▼               ▼              │
  seed candidate ──► evaluate(candidate × suite split × k trials) ──► EvalReport
        ▲                                                                 │
        │   OverseerBrief: candidate config, metric, suite description,   ▼
        └── child ◄── valve catalog, selection rule, report, traces ── decide()
```

### 5.1 Task: the universal unit of evaluation

```python
@dataclass(frozen=True)
class Task:
    id: str
    split: Split                          # "search" | "validation" | "heldout"
    instruction: str                      # everything the agent is told
    workspace_files: Mapping[str, str]    # relative path -> text, written into the trial workdir first
```

- **Grading data never appears on a `Task`.** The suite keeps reference answers and hidden tests to itself, so neither an agent nor the overseer can read them.
- **One shape covers every task style.** A Q&A task is an instruction alone. A coding task adds stub files. A Harbor task maps its `instruction.md` and environment onto the same shape.

### 5.2 Agent contract (framework seam)

```python
class AgentAdapter(Protocol):
    name: str
    def validate(self, candidate: Candidate) -> list[str]: ...       # problems; [] = valid; never raises
    def build(self, candidate: Candidate, model: ModelSpec,
              settings: Mapping[str, Any]) -> Agent: ...
    def describe_valves(self) -> str: ...                            # every editable valve, for the overseer
    def extension_spec(self) -> ExtensionSpec | None: ...           # how extensions are written; None if unsupported

class Agent(Protocol):
    def run(self, task: Task, workdir: Path, trace_dir: Path) -> AgentResult: ...

@dataclass(frozen=True)
class AgentResult:
    status: Literal["completed", "errored"]   # finished its run; says nothing about correctness
    final_text: str
    usage: Usage                               # tokens + cost_usd
    wall_clock_s: float
    error: str | None = None
    error_class: str | None = None             # agent_error | timeout | provider_error | quota | harness_load_error
                                               # | extension_error | model_mismatch
    load_report: LoadReport | None = None      # which extension files loaded; required when there are any
```

- **`run` never raises for agent-side failures.** It returns `status="errored"`, and it writes native traces into `trace_dir`.

**Extensions: first-class, native code.** Extensions are candidate code that hooks the agent loop:
- Pi extensions (`.ts`);
- Deep Agents middleware (`.py`);
- Strands hooks and plugins (`.py`).

They are a primary lever for harness evolution. A portable extension API would shrink to the lowest common denominator: the frameworks give the "same" hook different semantics. So the contract shares the shape around the code instead:

| Shared piece | What it is |
|---|---|
| `extensions/` | One directory name in every candidate (`EXTENSIONS_DIR`) |
| `ExtensionSpec` | Declared by each adapter: language, file suffixes, entry convention, pinned framework version, forbidden APIs (P3), and the pinned API reference text. It also holds a catalog over 10 neutral `LIFECYCLE_POINTS`, each mapped to the native API with support level and caveats: `before_run`, `system_prompt`, `before_model_call`, `after_model_call`, `wrap_model_call`, `before_tool_call`, `after_tool_call`, `register_tool`, `compaction`, `after_run` |
| `LoadReport` | Returned with every run of a candidate that has extensions: which files loaded, what each registered, and any runtime throws |
| `hive/extensions.py` | Trusted code. It picks the expected files, checks the report (any file not loaded → `harness_load_error`; a throw mid-run → `extension_error`) and renders the spec into the overseer's extension guide, the same way for every framework |

The **controller**, not the adapter, decides whether a run's extensions all loaded. An adapter that quietly skips a broken file can't make a candidate look like it ran as written (P8).

**Extensions can be packages.** `ExtensionSpec.package_entries` names the files that make a directory `extensions/<name>/` one extension: `index.ts`/`index.js` for Pi, `__init__.py` for the Python frameworks. The rest of the directory is helper modules and data files. A package is expected, loaded and reported by its directory.

**The overseer reads the whole API.** `ExtensionSpec.reference_dir` is the framework's own API source and docs at the pinned version, vendored in the repo under the adapter. The controller passes it in the brief, and the Claude Code overseer copies it read-only into `context/reference/`. It is vendored rather than read from the install so it is reproducible (P13), reviewed like code (P11), and readable from the overseer's sandbox.

**The whole surface is classified.** The rule: anything harness-shaped is a valve, and a lock must name the principle that requires it:
- `P3`: the model, effort, provider and sampling;
- `P12`: retries, tiers and other cost-changing settings;
- `isolation`: secrets, host config, the network beyond the gateway;
- `run`: timeouts, the framework version, turn and call ceilings.

Each adapter keeps a `Surface` table (`hive/agents/surface.py`). It lists every native option at the pinned version as expose, lock (with its principle) or irrelevant. A drift test enumerates the installed framework's options and fails on any the table doesn't classify. Each `VALVES.md` lists the locks and their reasons.

**Adapter obligations, every framework:**
- **Isolate the run** from user and global framework config.
- **Pass the candidate's own files explicitly.**
- **Check the pinned framework version.**
- **Derive status from the framework's own end-of-run signal,** never from an exit code.
- **Report usage and the model each response actually came from:** `model_mismatch` on any other model (P3).
- **Stop a timed-out run completely,** including the shell commands it started in their own sessions.
- **Run in the trial's container when given one** (`supports_sandbox`): the same argv in the framework's pinned image, with only the workdir, the trace dir and the files the adapter passes explicitly mounted.

**Process model.**
- **Pi** runs as a CLI subprocess (on the docker backend, in the `hive-pi` image).
- **The Python frameworks** run in a runner script under their own pinned venv (`.venvs/<framework>`, or `/opt/venv` in their image). The runner writes `trace.jsonl` (one line per model call, with usage and the reported model) and `result.json` (status, text, load report). `hive/agents/runner_protocol.py` is the single reader for both.
- **Cost** comes from a `prices` table in `[agent]`, because these frameworks don't compute dollars.

**Model gateway: the boundary for P3, P12 and the key.** Every real-provider model request, from every framework, goes through `hive/gateway`, a controller-side localhost proxy:
- **Per trial,** the controller mints a token and passes `ModelEndpoint(base_url, api_key=token)` to `Agent.run`. The provider key stays in the controller and never enters a trial.
- **Per request,** the gateway refuses (403, recorded as a violation) any other model, any effort other than `[model] thinking`, hosted tools, `n > 1`, non-default service tiers and background responses. It also refuses any sampling parameter: `temperature`, `top_p`, the penalties, `logit_bias`, `seed`, verbosity, audio output and `prediction`. Output caps (`max_*tokens`, `stop`) and tool routing (`parallel_tool_calls`, `tool_choice`) pass: they are how a harness uses the model, and frameworks set them themselves. This makes the gateway a sound P3 boundary for anything candidate code builds, so adapters don't need static bans to protect the model. It enforces `[evaluation] max_model_calls_per_trial`, and bills every call from the provider's own usage at `[model] prices`, streamed or not, including calls whose client disconnected.
- **After the run,** the trial's ledger is authoritative. Usage and cost come from the ledger, and any violation makes the trial `model_mismatch`. The ledger is written to `trial_dir/gateway.json`.
- **What it does not cover, on the host backend:** any same-user process can read another's exec environment (`ps eww`), including the controller's. The docker backend closes that: a trial container has its own process namespace, and it reaches the gateway only through a relay sidecar that is given the gateway's port and never the key.

**Execution backend: where trials run (P7).** `[execution] backend` picks one, and `hive.sandbox.open_backend` is the only code that reads it:
- **`host`** (the default, for scripted dry runs and the offline tests): trials are host processes, as above.
- **`docker`**: per trial, an `--internal` Docker network, an egress sidecar and the agent's container. The sidecar relays one port to the gateway and answers every other proxied request with 403, logging its target. External DNS and every other destination fail. Mounts appear at their host paths, so argv and traces read the same as on the host, and the backend refuses to mount the repository, the user's home or suite data into an agent container. A timeout stops the container itself. The backend knows nothing framework-specific: each adapter says which image, argv and files to use (`supports_sandbox`), and its host path is unchanged.
- **Images are pinned (P13).** `hive/sandbox/images.py` names every image, its base digest and build inputs; `scripts/build-images.sh` builds them. An image is labelled with a hash of its inputs, the backend refuses a stale one, the adapter re-runs its version check inside it, and `run_meta.json` records each image id.
- **What it does not catch:** a client that ignores the proxy variables, or a raw socket, is blocked by the network but leaves no record.

### 5.3 Suite contract (use-case seam)

```python
class Suite(Protocol):
    name: str
    def describe(self) -> str: ...                    # markdown for the overseer; never answers
    def metric(self) -> MetricSpec: ...               # name, how a task's reward in [0, 1] is computed
    def tasks(self, split: Split) -> list[Task]: ...  # splits are disjoint
    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade: ...

@dataclass(frozen=True)
class Grade:
    reward: float     # in [0, 1]
    detail: str       # what the agent produced and whether it passed; never the expected value
```

- **Each use case is one suite.** Its metric is defined in `grade` and `metric()`, and nowhere else.
- **Swapping suites is a one-line config change.**

### 5.4 Overseer contract (improvement seam)

```python
@dataclass(frozen=True)
class OverseerBrief:
    incumbent: Candidate          # the current best candidate: its config is what gets edited
    metric: MetricSpec            # what "better" means
    suite_description: str        # what the tasks look like and how they are graded
    valves: str                   # the agent adapter's describe_valves()
    selection_rule: str           # the controller's actual promotion rule, in words
    generation: int
    incumbent_report: Path        # search-split EvalReport (JSON)
    evidence_dir: Path            # the incumbent's search-split traces and workdirs
    history: Sequence[Mapping]    # earlier generations: ids, scores, decisions, rationales
    ...                           # evidence_origin, extension_guide, reference_dir
    attempts: Sequence[AttemptEvidence] = ()  # recent children: diff, child + parent reports, traces
    scope: str | None = None      # this proposal's remit, with [overseer] scopes

class Overseer(Protocol):
    name: str
    proposes_changes: bool        # False only for the null control
    def propose(self, brief: OverseerBrief, workspace: Path) -> Proposal: ...
    # optional: check_scopes(scopes) -> list[str], required before [overseer] scopes is allowed
```

The **Claude Code overseer** runs `claude -p` with its working directory set to a scratch workspace:

```
workspace/
  candidate/        # editable copy of the incumbent: the ONLY thing harvested
  context/          # suite.md, metric.md, valves.md, selection_rule.md, history.json,
                    # report.json, evidence/ (search-split traces + workdirs)
    attempts/<name>/  # recent children: attempt.json, diff.patch, report.json,
                      # parent_report.json, evidence/ (absent when there are none)
    remit.md          # this proposal's scope remit (only with [overseer] scopes)
  RATIONALE.md      # written by the overseer: observed (with cited evidence paths) / changed / why it should transfer
```

- **Tool limits:** Read, Grep, Glob, Edit and Write only (no Bash).
- **No user settings,** so no user hooks fire.
- **A dollar cap per proposal.**
- **Held-out results are never copied into the workspace.**
- **No file names a place outside the workspace.** Paths into a tree's own trials become relative to that tree's `evidence/`; every other path into the run, the repo or the brief is redacted.

The **null overseer** returns an unchanged copy, so the loop measures pure noise (P9). It accepts any scopes, and its N identical copies are scored once per generation.

### 5.5 Candidate: what the overseer edits

```
<candidate>/
  candidate.toml    # schema_version, agent (adapter name), description, [valves] (adapter-defined knobs)
  ...               # adapter-owned files. Pi: SYSTEM.md, APPEND_SYSTEM.md, extensions/*.ts, skills/<name>/SKILL.md
  team.toml         # optional: the team (roles, edges, limits); absent = one agent
  agents/<role>.md  # one prompt per team role; present iff team.toml is
  lineage.json      # parents, origin, rationale: excluded from the content hash
```

- **The candidate id is a content hash** of every file except `lineage.json`, so identical edits deduplicate (P4).
- **The model is not in the candidate (P3),** and neither is its thinking level.
- **Topology is candidate data: `team.toml` plus `agents/<role>.md`** (Pi first; being built in [tasks/pi-team-topologies.md](../tasks/pi-team-topologies.md)). It replaces the v0 `topology.yaml` sketch. TOML, because the standard library parses it, `candidate.toml` is already TOML and the project has no dependencies; the field names follow v0, so the change is in format only.
  - **No `team.toml` means one agent,** exactly as before. `agents/` without `team.toml`, or the reverse, is invalid.
  - **The entry agent is always `main`.** It is the single agent the candidate already describes (for Pi: `SYSTEM.md`, `APPEND_SYSTEM.md`, `[valves].tools`, extensions, skills). There is no `agents/main.md`. Deep Agents and Strands reserve the same name.
  - **Structure lives in `team.toml`; words live in `agents/<role>.md`.** Each role's whole prompt is its Markdown file. The split matches the two overseer scopes: `topology` owns `team.toml` and the set of role files, `single_agent` may edit existing role bodies.
  - **The shape is derived from the edges, never declared,** so it can't go stale when the overseer edits an edge. The adapter computes and records it: `single` (no edges), `manager-worker` (delegate edges only, all from `main`, depth 1), `hierarchical` (delegate edges only, depth ≥ 2), `peer` (message edges only), `self-decomposing` (one role with a delegate self-edge, reached from `main`), otherwise `mixed`.
  - **Every agent shares the trial's model, timeout and call cap** (P3, P12). Helpers never choose a model, and every helper's trace is kept (P6).
  - Schema v1:

```toml
# team.toml
schema = 1

[roles.worker]                 # prompt: agents/worker.md
description = "Implements one well-scoped subtask in the files it is given."
tools = ["read", "bash", "edit", "write"]   # built-ins only; team tools are added by HIVE

[roles.checker]
description = "Runs the tests and reports failures verbatim. Never edits."
tools = ["read", "bash", "grep"]

[[edges]]
from = "main"
to = "worker"
mode = "delegate"              # delegate: fresh child per call, its final text is the result
                               # message: standing peer with a mailbox, both directions

[[edges]]
from = "main"
to = "checker"
mode = "delegate"

[limits]
max_depth = 1                  # longest delegate chain below main
max_fanout = 3                 # tasks in one delegate call
max_concurrent = 3             # helpers running at once
max_agents_total = 8           # helpers started per trial
max_turns_per_child = 30
child_timeout_s = 240          # below the trial timeout, so main can still answer
max_result_chars = 20000
read_wait_max_s = 120
```

  - **Coordination rules are prompts, not keys.** v0's `coordination` block (handoff, parallelism, termination) is expressed in the role files and in `main`'s prompt, where the overseer can edit it as text. In v1 termination is always `main`'s: its answer is the one scored.

### 5.6 Results

- **`TrialOutcome`:** one agent run on one task. It is either `scored` (it has a reward) or `errored` (it has an `error_class`), and it carries usage, wall-clock time and a trace pointer.
- **`TaskOutcome`:** a task's k trials.
- **`EvalReport`:** one candidate on one split. It reports:
  - `measured_mean`: the mean reward over scored trials, for reporting;
  - `selection_score`: the mean over all tasks × k, with errored trials counted as 0, so a candidate can't hide hard tasks behind errors (P8);
  - `stderr`, cost and tokens.

## 6. The improvement loop

```
check splits are disjoint, seed valid, temp dir outside git        ← P7, P10
evaluate seed on search × k → incumbent; calibrate $/trial         ← P1 (noise floor: `hive noise`, before the run), P12
for generation in 1..G:
    stop if another search evaluation is not expected to fit       ← P12
    for each scope ([None] without scopes), while its evaluation would fit:   ← P11, P12
        brief the overseer with COPIES of incumbent, report, traces,
          and the recent children's diffs, reports and traces       ← P10, P7
        overseer.propose(brief) → child candidate in its workspace
        reject empty, invalid, unchanged, duplicate (earlier, or same as
          another scope's) and unjustified proposals (no spend)     ← P2, P4, P10
    for each surviving child, in scope order:
        skip it if the spend so far left too little budget          ← P12
        re-hash the snapshot, evaluate child on search × k          ← P4
        decide: child beats incumbent by > margin and ≥ seed        ← P9
    promote the best child that cleared the bar (ties: earlier)     ← P9
    append one row per proposal (scope, ids, scores, decision, rationale, citations, cost)
evaluate seed and final incumbent on heldout, once, if it fits     ← P7
```

The budget is **estimate-gated**:
- The seed's measured cost per trial prices every later evaluation.
- The loop never starts work it expects to push spend past `max_usd`.
- A run can still overshoot by the estimate's error.
- The overseer's own spend is bounded by its per-proposal cap.
- With scopes, a generation proposes only as many scopes as their evaluations are expected to fit together. The rest are recorded `over_budget`, unproposed, so no overseer spend goes on a child that could never be scored.

Bare-bones selection uses `selection_score` with a fixed margin. The noise-floor run (P1) exists as `hive noise`: it scores the seed N times on search under `max_usd`, suggests a margin (the MDE, floored at one score step), and `hive run` warns when the configured margin is below it. The 95% lower-bound rule and valve-diversity pressure (P9, P11) are the next additions.

### 6.1 Experience store layout

Modeled on the Meta-Harness paper's proposer filesystem: every candidate's files, scores and raw traces, which the overseer reads selectively.

- **Evaluations are stored per generation, not per candidate id.** The null control re-measures the same id each generation.
- **The overseer never touches this directory.** Its brief holds copies in temp dirs outside the repository, and every evaluation re-hashes its snapshot first.

```
experience/<experiment>/<run-id>/
  run_meta.json                        # config snapshot, git commit + dirty flag, process, stop reason, spend;
                                       # rewritten live (spent_usd, updated_at, generation_times) and in finally
  events.jsonl                         # append-only {ts, kind, generation, ...} per step, for live viewers
  candidates/<id>/                     # snapshot of every evaluated candidate, with lineage.json and, for a
                                       # child, diff_vs_parent.patch (neither is part of the id)
  evals/gen-000/report.json            # the seed on search (EvalReport)
  evals/gen-<NNN>/trials/<task>/<n>/   # workdir/ + trace/ for each trial of generation NNN's child
                                       # (gen-<NNN>-<scope>/ per scope with [overseer] scopes)
  heldout/seed/, heldout/final/        # scored once at the end; NEVER copied into an overseer workspace
  overseer/gen-<NNN>/                  # archived overseer workspace + proposal.json (with the session's id,
                                       # duration, turns and token usage) + transcript.jsonl or transcript.MISSING
                                       # (gen-<NNN>-<scope>/ likewise)
  crosssuite/<suite>/                  # `hive eval --suite <suite> --into <run>`: another suite's report
  generations.jsonl                    # one row per proposal: one per generation without scopes
  summary.json
```

### 6.2 What the overseer is given

The overseer is given exactly what you'd give a human engineer asked to improve the harness:
- the current candidate config (an editable copy);
- the evaluation metric;
- the suite description;
- the valve catalog;
- the real selection rule;
- the incumbent's search-split report with raw traces;
- the history of earlier attempts;
- the recent children themselves: what each changed, and its traces next to its parent's results;
- with scopes, its remit for this proposal.

It is never given the held-out split, the reference answers, the hidden tests or the controller.

### 6.3 Arms every experiment runs

| Arm | Label | What it is | Why |
|---|---|---|---|
| **Single-agent seed** | `seed` | Stock Pi plus our adapter | The baseline the proposal names |
| **Fixed topologies** | `fixed:hierarchical`, `fixed:peer`, `fixed:manager-worker` | Hand-written teams (`team.toml`, §5.5), each run as a seed with no generations | The "human managers" MGH predicts the overseer should beat |
| **Self-decomposing** | `fixed:self-decomposing` | One agent that can spawn copies of itself at runtime with no fixed roles (a delegate self-edge) | MGH's "let the model manage itself" contrast |
| **HIVE overseer** | `overseer` | The loop above, starting from the seed | The thing under test |
| **Null overseer** | `null` | The same loop, but proposals are unchanged copies | Shows how much "improvement" pure noise produces (P9) |

- **Every run records its arm** as `[experiment] arm`, copied into `run_meta.json` and `summary.json`, so results group by arm without parsing experiment names. The `fixed:` suffix is the team's derived shape (§5.5).
- **Fixed teams are pre-registered.** They are committed before their first scored run. A later change is a new seed directory with a logged reason, never an edit, so they can't be tuned on search results.
- **Every arm of a suite shares the model, timeout, suite, k, call cap and execution backend.** Only the name, seed, arm, generation count and scopes may differ. A cap that binds only on teams would starve them, and per-arm caps would hide cost (P12).
- A climb seeded from a fixed team is an optional extra arm, labelled separately from the `overseer` arm.

Other optimizers worth comparing against at the same evaluation budget, if time allows: scores-only (no traces), GEPA, and the `better-harness` or Strands `harness-optimizer` approaches.

## 7. Metrics

The proposal compares arms on task performance, cost, latency and consistency. Every suite reports all four, and multi-agent runs add a coordination block.

| Metric | Definition | Role |
|---|---|---|
| **Reward** | The suite's `grade` reward, as the mean over k trials and then the mean over tasks | **Primary**: the only thing selection optimizes |
| **Selection score** | Mean reward over all tasks × k, with errored trials counted as 0. A 95% lower bound comes next (P9). | Ranking and promotion |
| **Cost** | USD per task, and in total (eval plus overseer) | Tie-breaker; Pareto axis |
| **Latency** | Wall-clock time per trial | Reported |
| **Consistency** | Per-task standard deviation of reward across k trials; the share of tasks that flip between trials | Reported; drives the choice of k |
| **Coordination** (multi-agent only) | Agents spawned, delegation depth, tokens per agent call, share of tokens spent in coordination vs. work | Separates "better organization" from "more compute" (P12) |

**Reward composition is per suite.**
- Tasks with a binary verifier use the verifier's reward directly.
- Suites that need graded quality may add LLM judges. A judge that can't score abstains, and that's recorded as null, never as 0.
- Every judge must pass the P2 checks before its scores count.
- The P2 checks run per task, through each suite's real `grade`: `scripts/check-suite-tasks.py <suite> [task-id ...]` for an author, and `tests/test_suite_tasks.py` over every task. `bug_fix` ships code that already passes some hidden cases, so its no-op check is that the shipped code scores below 1.0 rather than 0.0.

## 8. Repository layout

One Python package. The core is flat; plug-ins live in one subpackage per role.

```
hive/
  contracts.py       # THE contracts: Task, Agent/AgentAdapter, Suite, Overseer, value types
  candidate.py       # candidate directory model + content hash + lineage
  registry.py        # name -> implementation, for agents, suites and overseers (one entry point)
  config.py          # experiment config loader (experiments/*.toml)
  evaluate.py        # run a candidate on a suite split × k -> EvalReport (trusted)
  selection.py       # promotion rule + its plain-language description (trusted)
  loop.py            # the improvement loop + experience store writer (trusted)
  sandbox/           # execution backends: host, or docker (per-trial containers, egress sidecar, image pins)
  cli.py             # `hive eval`, `hive run`
  agents/            # pi/ (real), scripted/ (test double for zero-cost dry runs)
  suites/            # exact_answer/ (smoke test), python_functions/, bug_fix/, workspace_questions/ (later: harbor/)
                     #   + shared graders: hidden_cases/ (verifier), answer_matching.py; task_dirs.py, task_checks.py
  overseers/         # claude_code/ (prompt.md and scopes/<scope>.md live here), null/
harnesses/           # hand-written seed candidates
docker/              # Dockerfiles and locks for the framework images (built by scripts/build-images.sh)
scripts/             # build-images.sh, setup-framework-venvs.sh, check-suite-tasks.py (one task's format and P2 checks)
experiments/         # ONE file per experiment: model, suite, k, G, margin, $ cap, overseer
experience/          # gitignored: run outputs, the overseer's evidence
tests/
docs/  tasks/
```

- **Single source of truth.** Every tunable lives in `experiments/<name>.toml`. Every prompt lives in a file beside the code that sends it (`hive/overseers/claude_code/prompt.md`). Nothing is inlined in loop code.
- **Write fences.** The overseer edits only `workspace/candidate/`. The controller harvests that directory and `RATIONALE.md`, and nothing else.

## 9. Known pitfalls (checklist)

Each item is documented behavior of the tools or a standard failure mode of evaluation loops. Each one should be guarded by a controller check or a test.

- [ ] Exit codes don't mean success. **Count completed trials.** Pi `--mode json` doesn't signal failure through its exit code, so **parse `stopReason`**.
- [ ] Pi silently skips project `.pi/` resources in headless mode. **Install into `PI_CODING_AGENT_DIR` and check `load_report.json`.**
- [ ] Pi's reference subagent extension runs children with `--no-session`. **HIVE's team runtime never passes it: each child's session goes to `<trace>/children/<id>/`, linked to its parent by `team/log-*.jsonl` and a `hive_team` session entry; ATIF linking is still to come.**
- [ ] Pi's global `settings.json` and `models.json`, and its runtime catalog refresh, can change behavior and cost numbers. **The adapter runs Pi against a per-run agent dir with locked settings and a gateway-only `models.json`, plus `--offline`.**
- [ ] Extension TypeScript isn't typechecked when it loads. **Run `tsc --noEmit` and a real load check in `validate`.**
- [ ] Harbor forces an old Pi (0.85.1) when MCP servers are configured. **Avoid MCP in harness specs, or override the pin.**
- [ ] Usage caps and quotas look like task failures. **The Pi adapter classifies them as `quota` (errored, not failed). Next: stop a generation when ≥50% of trials hit it.**
- [ ] A broken judge (bad key, model outage) quietly collapses rewards. **Run a judge health check before each generation; an abstaining judge is null, never 0.**
- [ ] A task that never ran can look like a cheap failure. **Flag trials with zero tokens or zero cost.**
- [ ] A coding-agent overseer fixates on one idea. **Track explored valves and push toward unexplored ones.**
- [ ] Best-of-population rises with noise alone. **Use the null-overseer arm and promotion margins.**
- [x] On the host, an agent with `bash` can read the repository, including the `python_functions` hidden cases. **The docker backend runs agents and verifiers in separate containers, every real-run experiment uses it, and a host run is labelled unisolated.** Guarded by the mount refusal and `tests/test_sandbox_docker.py` (`-m docker`).
- [x] On the host, trials have open network access, so an agent can fetch rubrics or answers. **In a container, egress is limited to the model gateway and denied attempts are recorded on the trial.** Guarded by `tests/test_sandbox_docker.py` (`-m docker`). ([tasks/container-isolation.md](../tasks/container-isolation.md))
- [x] The overseer can justify an edit with no evidence. **Require cited evidence paths in `RATIONALE.md` and check that they exist.** The controller does this before any spend (`hive/citations.py`, status `unjustified`).

## 10. Budget model

```
attempts ≈ (1 + (G − 1) · N) · tasks · k        # overseer arm
         + arms_fixed · tasks · k               # seed, fixed topologies, self-decomposing, null
cost     ≈ attempts · $/attempt · topology_multiplier
```

- **N is `len([overseer] scopes)`,** or 1 without scopes. Identical children within a generation are paid for once.
- **Worked example.** Use a 20-task search set, k = 5, G = 6 generations, N = 3 proposals each. The overseer arm alone is 16 candidates × 100 = 1,600 attempts.
- **At frontier-model prices this adds up fast.** The Meta-Harness paper reports about $500 per iteration on full Terminal-Bench 2. A class budget needs a cheap base model, low reasoning effort, and small slices.
- **Multi-agent topologies multiply cost** by the number of agents involved.
- **Measure before committing.** Calibrate `$/attempt` from the seed's noise-floor run before committing to G and N.

## 11. Open decisions

These are for the team. Each has a default, so work can go ahead until someone overrides it.

| Decision | Default until decided | Why it matters |
|---|---|---|
| **Use case and suite** (proposal week 1) | Coding: a 30–40 task slice of Terminal-Bench 2.0, split by difficulty into search, validation and held-out | P14 headroom; the Harbor registry has it ready |
| **Base model** | The cheapest current Claude or OpenAI model that puts the single-agent seed at 30–70% on the slice | P3, P14, budget |
| **Total budget** | Set a dollar cap per experiment and per semester before the first run | Sets G, N, k |
| **Second framework** | Strands (default lean) or Deep Agents (matches the proposal); decide in week 6 | Portability proof only |
| **Reward for coding suites** | The verifier's binary reward first; add LLM judges only if the reward is too coarse | Judges add cost and variance |

## 12. References

- Project proposal: the CS 4701 course submission (not in this repo; it lists student NetIDs)
- Meta-Harness paper: <https://arxiv.org/abs/2603.28052>, code at stanford-iris-lab/meta-harness
- Mismanaged Geniuses Hypothesis: <https://alexzhang13.github.io/blog/2026/mgh/>
- Harbor: <https://github.com/harbor-framework/harbor>
- Pi: <https://github.com/earendil-works/pi>, <https://pi.dev/docs/latest>
- Harness² paper: <https://arxiv.org/abs/2610.14224>, code at google-research/harness2
- Research notes: [harbor-and-meta-harness](research/harbor-and-meta-harness.md) · [pi-harness](research/pi-harness.md) · [langchain-deep-agents](research/langchain-deep-agents.md) · [aws-strands](research/aws-strands.md) · [harness2](research/harness2.md)
