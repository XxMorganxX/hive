# Pi team topologies: teams as candidate data, fixed baseline teams as arms, per-agent records

Spec and working log. Nothing here is built yet. It synthesizes three competing designs (a minimal locked extension, a declarative compiler, and a measurement-first design) and the three reviews of them. The base is the minimal locked extension. Ideas from the other two are grafted in, and every flaw the reviews called fatal is resolved below (§ "Review flaws and how they are resolved").

Read [docs/FOUNDING_PRINCIPLES.md](../docs/FOUNDING_PRINCIPLES.md) §5.5, §6.3 and §7 first. This design changes §5.5 (see D1, D4).

## For the report (plain language)

This section is written for the person writing the final report. It needs no knowledge of the code.

**The research question.** HIVE is a loop that improves an AI coding agent's setup (its "harness") while the AI model stays fixed. An overseer proposes one edit at a time. HIVE scores the edited harness on a set of coding tasks and keeps the edit only if the score beats the current best by more than random noise. The project asks: can this loop improve how a *team* of Pi coding agents is organised, compared with one Pi agent alone and with three hand-designed teams (hierarchical, peer-to-peer, manager-worker)?

**What we found when we looked at the code.**

1. **HIVE works end to end for one agent.** The evaluator, the improvement loop, the overseer, the safety walls (each task runs in a locked Docker container that can only reach HIVE's model gateway) and three 50-task suites are built.
2. **A Pi harness can only describe one agent today.** Its only adjustable "knob" is the list of tools.
3. **Pi has no built-in teams, on purpose.** Its authors ship an example plug-in that starts helper Pi agents instead. That example deletes the helpers' records and lets helpers choose their own model. Both break HIVE's rules: every agent's record must be kept, and the model never changes within an experiment.
4. **The safety walls already cover helpers.** A helper started inside the task's container uses the same locked settings and the same one-task password to the gateway. It can reach nothing else, and every model call it makes is counted against the task's budget.
5. **Cost cannot be split by agent yet.** The gateway logs every model call but not which agent made it. The proposal asks for "tokens per agent call", so this must be added.
6. **Fairness needs care.** Teams use more model calls. A team can look better just by spending more. All the agents in a team also share one per-task call limit (50 today), so a team could also be starved by a limit a single agent never hits.
7. **Records are missing for the week-8 comparison.** There is no label saying which experiment arm a run belongs to, no cost per agent, no timing below the whole task, and consistency numbers only exist in the separate noise run.
8. **The other two frameworks in HIVE (Deep Agents and Strands) already support simple teams**, one level deep. Their vocabulary (roles, delegation, depth, fan-out) is reused here so results line up.

**What we will build.**

- A Pi harness may now include a short `team.toml` file. It names the helper agents ("roles"), says who may hand work to whom, and sets limits. Each role's instructions are a plain Markdown file, `agents/<role>.md`. No `team.toml` means one agent, exactly as today.
- One small plug-in, written and locked by HIVE, runs the team inside the container. It gives agents tools to hand off work (`delegate`) and to message teammates (`send_message`, `read_messages`). It starts each helper as a separate Pi process with the right locks, enforces the limits, and keeps every helper's record.
- Every model call is tagged with the agent that made it. Reports show cost, tokens and time per agent, and the share of tokens spent coordinating rather than working. That separates "better organised" from "spent more".
- Three hand-written teams become fixed experiment arms, frozen in git before their first scored run:
  - **Manager-worker:** a manager splits the task among up to three workers who run at the same time, then combines and checks their work.
  - **Hierarchical:** a director hands the job to a lead. The lead hands pieces to a coder and a tester. Two levels.
  - **Peer-to-peer:** three equal engineers work at the same time and coordinate only by messaging each other.
  - An optional fourth, **self-decomposing:** one agent that may split its own work among copies of itself.
- During the improvement climb, the overseer changes the team by editing those plain files. A new rule stops a "team" edit from quietly rewriting prompts too.
- Every arm runs under the same model, time limit and (raised) call limit, so the comparison is fair. Cost is always reported next to accuracy.

**Honest limitations to state in the report.**

- Peers end when the main agent ends; the main agent's answer is the one scored. Peers are equal in role, not in who decides when to stop.
- Parallel workers share one folder. They can step on each other's files; the manager's prompt assigns files to avoid that.
- An agent's own shell could start extra Pi processes outside the team plug-in. Those still use the locked model and budget, and HIVE counts them, but the team limits don't apply to them.

**What still blocks real results.** No real run can start until `OPENAI_API_KEY` is set. Everything in this plan can be built and tested before that without paying for model calls.

## Goal

1. Let a Pi candidate describe a multi-agent team as data the overseer can edit, run that team inside the trial container under every existing wall, and keep every agent's trace.
2. Ship hand-written hierarchical, manager-worker and peer-to-peer teams (plus optional self-decomposing) as fixed experiment arms next to the single-agent seed (§6.3).
3. Record what the week-8 comparison needs: reward, cost, latency and consistency per arm, plus the §7 coordination block (agents spawned, depth reached, tokens per agent call, coordination-vs-work share).
4. Change nothing for a candidate without a team: byte-identical argv to today.

## Approach

- **The team is candidate data.** `team.toml` holds the structure (roles, edges, limits). `agents/<role>.md` holds each role's prompt. Both are content files, so they are hashed into the candidate id (P4). Only the Pi adapter interprets them; the loop stays topology-blind (P5).
- **HIVE owns the runtime.** One TypeScript file, `hive/agents/pi/team/hive-team.ts`, is the only code that starts helpers. It is mounted read-only as a single file, and candidates can't edit it.
- **Python compiles, TypeScript executes.** `PiAdapter.build` turns `team.toml` into a JSON plan: each role's exact argv tail, its edges, the limits. The plan travels in an env var (`HIVE_TEAM`), which the running agent cannot change. The TS side only prefixes the binary, adds the session dir and the task text, and enforces limits. All argv logic is pinned by offline Python tests.
- **Helpers are separate `pi` processes** in the same container. They inherit `PI_CODING_AGENT_DIR`, so they read the same locked `settings.json` and the same gateway `models.json` with the trial token. They never get `--model` and never get `--no-session`.
- **Attribution at the gateway.** `models.json` gains a header whose value names an env var. Each process labels its own calls. The gateway records the label on every call. The gateway ledger stays the one source of cost truth.
- **Measure first.** Gateway attribution and timing are built and proven with the real Pi binary before any team code depends on them.

## Decisions

Each entry: the choice, why, and the alternative rejected.

- 2026-12-07 **D1. TOML, not YAML.** File `team.toml`, `schema = 1`. Why: stdlib has `tomllib` and no YAML parser; `candidate.toml` is TOML; the project has no dependencies. Field names follow the §5.5 v0 sketch so the format change is cosmetic. Rejected: `topology.yaml`, which needs a new dependency or a homemade parser. §5.5 is updated in the same change.
- 2026-12-07 **D2. The topology is a file pair, not a valve key.** `team.toml` + `agents/<role>.md`. `VALVE_NAMES` stays `("tools",)`. Why: topology diffs stay isolated (P10, one change); the topology scope can own whole paths. Rejected: `[valves.topology]`, which mixes scopes and makes diffs noisy.
- 2026-12-07 **D3. The entry agent is always `main`.** It is today's single agent: `SYSTEM.md`, `APPEND_SYSTEM.md`, `[valves].tools`, the candidate's extensions and skills. There is no `agents/main.md`. Why: same reserved name as Deep Agents and Strands; no-team candidates are unchanged. Rejected: a configurable entry role.
- 2026-12-07 **D4. `kind` is derived from the graph, never declared.** The adapter computes the shape (`single`, `manager-worker`, `hierarchical`, `peer`, `self-decomposing`, `mixed`) and records it. Why: a declared label goes stale when the overseer edits edges. Rejected: a declared `kind` checked against the edges, which adds validation surface for no information.
- 2026-12-07 **D5. The plan travels in an env var; the runtime is a read-only single-file mount.** Why: the agent dir, trace dir and workdir are all writable by the agent's `bash`. A plan or runtime file there could be rewritten to drop isolation flags or `--no-session` from children. Env is fixed for the running process, and `forbidden_mount_problem` allows single files under `hive/` (it rejects only directories). Rejected: writing `hive-team.json` into the agent dir, or copying the runtime there.
- 2026-12-07 **D6. Helpers are separate `pi` processes, not in-process `createAgentSession`.** Why: one session file per agent, a clean per-child kill and timeout, the same isolation flags, and a separate crash domain. Rejected: in-process sessions, which share the parent's heap and write sessions into the agent dir.
- 2026-12-07 **D7. Peers use concurrent `pi -p` processes and file mailboxes.** Peers are started at main's start, run at the same time, and talk through `send_message` / `read_messages`. `read_messages` blocks *inside the tool* (polling the filesystem, not the model) until a message arrives or `wait_s` passes, so waiting costs one model turn per delivery, not per poll. Main's end writes a `STOP` sentinel. Why: real concurrency, simple, testable offline. Rejected: (a) synchronous request/reply resumed with `-p --continue --session-dir` (not concurrent, so a weak peer arm, and unverified on the real binary); (b) long-lived `--mode rpc` peers with a router (the riskiest, least verifiable piece of any design).
- 2026-12-07 **D8. One call cap and one timeout for every arm of a suite.** Raise `max_model_calls_per_trial` for all arms together (proposed 150), after the seed's noise run shows the single agent never reaches it. The single-agent seed, the null arm and every team arm share the value. Why: a cap that binds only on teams starves them; per-arm caps hide cost. Teams then pay for coordination inside a non-binding cap, cost shows on the reward-vs-cost frontier, and `limit_reached` rate is reported per arm. Rejected: keeping 50 for all arms (starves teams), and per-arm caps (the P12 confound). The number is an open question for Morgan.
- 2026-12-07 **D9. Helpers get built-in tools only in v1**, plus the team tools their edges imply. Candidate extensions and skills apply to `main` only. Why: keeps static checks valid, keeps the load-check surface at one process, makes the trust boundary obvious. Rejected: per-role extensions and skills (wider load and trust surface; later).
- 2026-12-07 **D10. Role prompts append to Pi's stock prompt.** Every helper gets `--system-prompt ""` and its role file as the append prompt, passed the same way the adapter passes `APPEND_SYSTEM.md` today. Why: every agent in every arm sits on the same stock prompt, so prompt-writing effort between arms differs only in the role text. Rejected: per-role replacement prompts.
- 2026-12-07 **D11. Helper failures come back to the parent as error tool results.** A child crash, timeout, turn limit or refusal is a tool result the parent can react to. Exceptions that end the trial: a child on another model (`model_mismatch`, the existing check) and a team-limit violation (D13). Why: the parent deciding what to do with a failed worker is part of the topology. Rejected: Deep Agents' behaviour (any subagent error ends the run).
- 2026-12-07 **D12. Candidate extensions may not build agents.** Static checks reject a candidate extension that registers `delegate`, `send_message` or `read_messages`, or calls `createAgentSession`. Spawning `pi` through `child_process` can't be caught statically; it is caught at runtime as `unregistered_child` (D13). Why: team structure must be declared so it is described to the overseer (P11) and attributed (P12). Rejected: an extension escape hatch like Strands'.
- 2026-12-07 **D13. Limit counters inside the container are advisory; the controller checks after the run.** The runtime's slot files live in a writable mount, so `bash` could reset them. After the run the adapter and controller count agents from sources the agent can't rewrite after the fact: distinct agent labels and unattributed calls in the gateway ledger (held by the controller), plus child session files. If the count of agents exceeds `max_agents_total + 1`, or a session exists that the runtime didn't register, the trial is errored with class `team_violation` and scores 0 in selection. Why: tampering can't pay. The gateway call cap and model lock stay the hard walls. Rejected: trusting the in-container counters; or building a broker process outside the container (much more code).
- 2026-12-07 **D14. Fixed team seeds are pre-registered.** They are committed before their first scored run. Any later change is a new seed directory with a logged reason. Why: they are the "human manager" controls (§6.3); tuning them on search results would contaminate the comparison.
- 2026-12-07 **D15. The controller enforces scope.** Each adapter exposes `scope_paths()`. For Pi, `topology` → `("team.toml", "agents/")` for *creating or removing* role files and `team.toml`; `single_agent` → everything else plus the bodies of existing role files. A scoped child whose diff touches paths outside its scope gets status `out_of_scope` (same pattern as `unchanged`). Why: otherwise a topology proposal can quietly rewrite prompts, and a gain can't be credited to topology. Rejected: text-only scope remits.
- 2026-12-07 **D16. Every trial's wall clock is measured by the controller.** Why: the agent's self-reported `wall_clock_s` counts container start-up inconsistently across arms. Rejected: keeping self-reported latency.

## Spec

### 1. Candidate format

New allowed entries in `ALLOWED_TOP_LEVEL` / `DIRECTORIES` (adapter.py ~180-183): `team.toml` (file) and `agents/` (directory of `<role>.md` files only).

```toml
# team.toml
schema = 1

[roles.worker]
description = "Implements one well-scoped subtask in the files it is given. Returns a summary of edits and test output."
tools = ["read", "bash", "edit", "write"]   # built-ins only; team tools are added by HIVE

[roles.checker]
description = "Runs the tests and reports failures verbatim. Never edits."
tools = ["read", "bash", "grep"]

[[edges]]
from = "main"
to = "worker"
mode = "delegate"          # delegate: fresh child per call, its final text is the result
                           # message: standing peer, talks through mailboxes, both directions

[[edges]]
from = "main"
to = "checker"
mode = "delegate"

[limits]
max_depth = 1              # longest delegate chain below main; 1..3
max_fanout = 3             # tasks in one delegate call; 1..8
max_concurrent = 3         # helpers running at once, whole trial; 1..7 (gateway allows 8 in flight; main keeps one)
max_agents_total = 8       # helpers started per trial; 1..16
max_turns_per_child = 30   # a child past this many turns is stopped; 1..200
child_timeout_s = 240      # per child; must be < [agent] timeout_s - 20
max_result_chars = 20000   # a child's returned text is cut here, with a marker
read_wait_max_s = 120      # ceiling for read_messages wait_s; 1..300
```

`agents/worker.md` is the whole role prompt (no frontmatter). Structure lives in `team.toml`; words live in `agents/`. That split matches the two scopes (D15).

**Team tools** (reserved names, added by HIVE to the caller's `--tools`):

- `delegate({tasks: [{to, task}]})`: 1..`max_fanout` tasks. `to` is an enum of the caller's delegate edges. Returns one block per task: `## <to> (<agent_id>) [status]`, then the child's last assistant text, cut to `max_result_chars`.
- `send_message({to, text})`: `to` is a peer or `"all"`. Returns at once ("queued").
- `read_messages({wait_s})`: returns queued messages for the caller, `"none"` at timeout, or `terminate: true` after `STOP`.

**Coupling.** HIVE adds `delegate` to an agent's tools iff it has a delegate out-edge, and the two message tools iff it has a message edge. `[valves].tools` and role `tools` may not list team tools (a stale list can't silently disable them).

**Shapes (derived, D4).** `single`: no edges. `manager-worker`: delegate edges only, all from main, depth 1. `hierarchical`: delegate edges only, depth ≥ 2. `peer`: message edges only. `self-decomposing`: one role with a delegate self-edge reached from main. Anything else: `mixed`.

### 2. Validation (`hive/agents/pi/team.py`, called from `PiAdapter.validate`)

Each item is one rule and one test.

1. `agents/` without `team.toml`, or the reverse, is invalid. `schema` must be 1. Unknown keys are rejected at every level.
2. Role names match `^[a-z][a-z0-9_]{0,31}$`. Reserved: `main`, `all`, the team tool names, Pi built-in tool names.
3. Each role has a non-empty `agents/<role>.md`. Each `agents/*.md` has a role. `agents/` holds only `.md` files.
4. `description` is non-empty and ≤ 1000 chars. Role `tools` ⊆ Pi built-ins.
5. Edge endpoints are `main` or known roles. No duplicate edges. `mode` ∈ {delegate, message}. No delegate edge into `main`.
6. Every role is reachable from `main`. `main` has ≥ 1 out-edge.
7. Delegate cycles are allowed only as a self-edge (self-decomposing); any other cycle is rejected. Runtime depth is bounded by `max_depth` either way.
8. A role may not be both a delegate target and a message peer. Message edges are treated as two-way.
9. Limits within their ranges. `max_concurrent` ≥ number of peers (peers are long-lived). `max_agents_total` ≥ number of peers.
10. `child_timeout_s < [agent] timeout_s - 20`. This needs experiment settings, so it runs in `build()`.
11. No candidate extension registers a team tool name or calls `createAgentSession` (literal scan, same machinery as `extension_tool_problems` / `forbidden_call_problems`).
12. `"agents"` is added to the `missing_reference_problems` tuple (adapter.py ~1049), so a prompt that names a role file must ship it.

### 3. Runtime

**Build (`PiAdapter.build`).**

- `read_layout` returns `team` and `roles` (new `PiLayout` fields).
- `compile_team(layout, model, settings) -> TeamPlan` (frozen). For each role it holds the argv tail:
  `--mode json -p <ISOLATION_FLAGS> [--offline] --thinking <L> --tools <role tools + team tools> --system-prompt "" --append-system-prompt <role file, as APPEND_SYSTEM.md is passed> [-e <hive-team.ts> only if the role has out-edges]`.
  Never `--model` (the child inherits the locked `defaultModel`). Never `--no-session`.
- Main's argv gains `-e <hive-team.ts>` and its team tools. A no-team candidate's argv is byte-identical to today (golden test).
- Env, added explicitly to `CONTAINER_ENV` and the host env: `HIVE_TEAM=<plan JSON>`, `HIVE_AGENT=main`, `HIVE_TEAM_DEPTH=0`, `HIVE_TEAM_DEADLINE_MS=<trial start + timeout_s - 20 s>`.
- Mounts: `hive-team.ts` read-only at its host path, as a single file.
- `gateway_models_json` adds `"headers": {"x-hive-agent": "HIVE_AGENT"}`. Pi 0.75.3 resolves a header value as `process.env[value] || value`, so each process sends its own label. The gateway builds upstream headers fresh, so the label is never forwarded.

**Runtime (`hive-team.ts`, imports only `node:*`).**

- Reads `HIVE_TEAM`, its own role from `HIVE_AGENT`, its depth from `HIVE_TEAM_DEPTH`. Registers only the tools its edges allow.
- **Binary.** Prefixes the argv tail with `process.execPath` + `process.argv[1]`: the same Node and the same `cli.js` the parent runs. In the container that is the pinned image binary; on the host it is the binary the adapter launched (`pi_bin`), so the version stays pinned. This is the one value only the TS side can know.
- **Spawn.** Appends `--session-dir <trace>/children/<agent_id>/` and `"Task from <caller>:\n<task>"` (never starts with `-` or `@`). `stdio: ["ignore","pipe","pipe"]` (an open stdin makes Pi wait). `detached: true` so a child's process group can be killed. Child stdout and stderr are tee'd to `<trace>/children/<agent_id>/events.jsonl` and `stderr.txt`.
- **Child env.** `{...process.env, HIVE_AGENT: <role>-<n>, HIVE_AGENT_PARENT: <caller id>, HIVE_TEAM_DEPTH: d+1, HIVE_TEAM_TOOLCALL: <toolCallId>}`. `PI_CODING_AGENT_DIR` and, on the host, `HIVE_TRIAL_ID` pass through, so the locked settings, the gateway token and the leftover-process sweep all still apply.
- **Guards.**
  - Depth: a child at `max_depth` never gets `-e hive-team.ts`. On load the runtime also refuses to register tools past the limit.
  - Agent count: slot files `<trace>/team/slots/<k>` created with `O_EXCL` for k < `max_agents_total`. `n` in the agent id is the slot index, so ids are unique across processes. No slot → error result "agent limit reached".
  - Concurrency: running slots `<trace>/team/running/<k>` (`O_EXCL`, k < `max_concurrent`), held while a child runs, polled every 200 ms until one frees or the deadline arrives.
  - Fan-out: schema `maxItems`, re-checked in `execute`.
  - Turns: the parent counts `turn_start` events on each child's stdout. Past `max_turns_per_child`: SIGTERM, 5 s, SIGKILL. Status `turn_limit`.
  - Time: child deadline = `min(HIVE_TEAM_DEADLINE_MS - 10 s, now + child_timeout_s)`. On expiry the same kill sequence. Status `timeout`. The 20 s reserve lets main still answer after its children die.
  - Abort: the parent's abort signal kills its children.
  - These counters are advisory (D13); the hard checks happen after the run.
- **Verdict per child** comes from its own `agent_end` / `stopReason` / errors, never its exit code (P8). Stderr `Failed to load extension` → status `load_failed`.
- **Peers (D7).** On main's first turn (event name to confirm in `types.d.ts`: `before_agent_start` or `session_start`), main's runtime starts every standing peer with the task text plus "you are `<id>`; your peers are …". Mailboxes are `<trace>/team/mailbox/<to>/<seq>-<from>.json`, written atomically (temp file, then rename). `read_messages` polls the filesystem inside the tool. On main's `agent_end` the runtime writes `<trace>/team/STOP`; peers' next `read_messages` returns `terminate: true`; after a 15 s grace, stragglers are killed. A peer killed this way is recorded `terminated_by_entry_end`, not missing.
- **Records.** One log file per process, `<trace>/team/log-<agent_id>.jsonl` (no interleaving), ISO time plus monotonic ms on each line:
  - `spawn {id, role, parent, parent_tool_call_id, depth, mode, argv_sha256}`
  - `end {id, status, stop_reason, turns, wall_ms, result_chars, truncated, usage}`
  - `refused {reason}`, `message {from, to, chars}`, `message_dropped {from, to}`
  - The runtime also calls `pi.appendEntry("hive_team", {...})` so the link shows in the parent's own session.
- Nothing goes in the workdir. Scratch goes to `/tmp/hive-team/<id>`.

**Budgets.** One trial timeout for the whole tree (the container kill, or `TrialProcesses` on the host). One call cap shared by every agent (D8). The gateway's 8 in flight bounds parallelism; a 429 there is returned before `_reserve_call`, so it doesn't spend the cap. Memory (4 GB, shared) is the binding container limit: each Pi process is about 150-250 MB, so `max_concurrent ≤ 7` is the ceiling and 3 the default.

### 4. The fixed baselines

All live in `harnesses/pi-team-<shape>/`: `candidate.toml` (main's tools, copied from `pi-baseline`), `team.toml`, `agents/*.md`, an `APPEND_SYSTEM.md` with main's coordination rules, and a README stating the design rationale. No `SYSTEM.md`, so every agent sits on the stock prompt. Prompts are short and task-agnostic, because the same team runs on all three suites. Committed before any scored run (D14).

**manager-worker** (`pi-team-manager-worker`; depth 1, parallel)
- main = manager. Tools: read, ls, grep, find, bash. No edit or write, so it must delegate changes.
- Roles: `worker` (read, bash, edit, write), `checker` (read, bash, grep).
- Edges: main → worker, main → checker (delegate).
- Limits: `max_fanout = 3`, `max_concurrent = 3`, `max_agents_total = 8`.
- Manager's rules: read the task and relevant files; split into ≤ 3 independent subtasks with disjoint files; one `delegate` call with all of them; inspect the combined diff; delegate one checker run; at most one corrective round; answer. On a single-file task it delegates one worker, which is the honest degenerate case.
- Worker: touch only the files named, run the narrowest test, report changed files and open issues.

**hierarchical** (`pi-team-hierarchical`; depth 2, sequential)
- main = director. Tools: read, ls, grep, find. States the goal and acceptance criteria, delegates to `lead`, reviews the lead's report, may re-delegate once, answers.
- Roles: `lead` (read, ls, grep, find, bash), `coder` (read, bash, edit, write), `tester` (read, bash).
- Edges: main → lead; lead → coder; lead → tester (all delegate).
- Limits: `max_depth = 2`, `max_fanout = 1`, `max_concurrent = 1`, `max_agents_total = 8`.
- Lead: plans, sends each step to `coder`, sends verification to `tester`, loops until the tester passes or two rounds are used, reports up. Tester writes no code; it runs and reads tests and reports pass or fail with evidence.

**peer-to-peer** (`pi-team-peer`; concurrent peers, message edges)
- Agents: main (read, bash, edit, write), `critic` (read, bash, grep, find), `tester` (read, bash, write; writes only under `/tmp/hive-team/`).
- Edges: message between every pair (main ↔ critic, main ↔ tester, critic ↔ tester).
- Limits: `max_depth = 1` (unused), `max_concurrent = 2`, `max_agents_total = 2`, `max_turns_per_child = 25`.
- All three start on the task at once. main edits. The critic reads main's diff (`git diff` through bash) and messages concrete defects. The tester writes and runs adversarial checks outside the workdir and messages failures. Idle peers call `read_messages`. main calls `read_messages` once before answering and finishes when the tester reports green or its own checks pass.
- Termination: entry decides; only main's answer is scored. State this in the report.

**self-decomposing** (`pi-team-self-decomposing`; optional, §6.3's contrast arm)
- main (read, bash, edit, write) → `general` (delegate); `general` → `general` (delegate self-edge).
- `general` has main's tools; its prompt: "Your role is defined by the task text you receive. Split work further only if it helps."
- Limits: `max_depth = 2`, `max_fanout = 4`, `max_concurrent = 3`, `max_agents_total = 8`.

### 5. Data capture

**Gateway (`hive/gateway/gateway.py`).** `GatewayCall` gains `agent: str | None` (from `x-hive-agent`, sanitized to `[A-Za-z0-9_#-]{1,64}`, else `None`), `started_at`, `duration_s`, and `request_id` (the relayed `x-request-id`). The label is attribution only; the token, cap and model lock don't depend on it.

**Adapter (`interpret_run`), after the existing checks.**
- Reads `<trace>/team/log-*.jsonl` into `RawPiRun.team_runs`.
- Writes `<trace>/children/<id>.MISSING` for a registered child with no session (P6).
- Flags `unregistered_child` for a session file the runtime didn't register.
- Sums every agent's usage (closes the gap where only the main stream counts, adapter.py ~1444-1448). The gateway ledger still overrides on real runs.
- Classifies each assistant message in every session: **coordination** (its tool calls are only team tools), **work** (any other tool), **answer** (text only). Sums tokens per class.
- Writes `<trace>/team_summary.json`: shape, agents spawned, max depth reached, per-agent records, token classes, messages, refusals, missing, unregistered.
- A child `load_failed`, or a failed load of `hive-team.ts` itself (reported as extension `hive:team`, with a detail naming HIVE's runtime), is `harness_load_error`.

**Controller (`hive/evaluate.py`).**
- Measures the trial wall clock itself (D16).
- `_apply_ledger` groups calls by `agent` into `gateway.by_agent {label: {calls, input_tokens, output_tokens, cost_usd, duration_s}}` and counts `unattributed_calls`.
- Applies the D13 check: distinct labels > `max_agents_total + 1`, or any `unregistered_child` → `team_violation`.
- `outcome.json` gains a `team` block: shape, agents spawned, max depth, per-agent (role, parent, calls, tokens, cost, wall, status), `coordination_token_share` (labelled an estimate from sessions), unattributed calls, refusals, `parallelism = Σ agent wall / trial wall`.
- `report.json` gains:
  - a `coordination` roll-up: mean agents spawned, mean depth, tokens per agent call, coordination share, cost by role, `limit_reached` rate;
  - per-task `sd` and `flips` across k, plus the overall flip rate (all runs, not only noise runs).
- `TrialOutcome`, `AgentResult` and `EvalReport` gain optional, framework-neutral fields; `None` for single-agent runs. Deep Agents and Strands can fill them later.

**Run records (`hive/loop.py`, `hive/config.py`, `hive/candidate.py`).**
- New optional adapter method `describe_topology(candidate) -> dict | None` (shape, roles, edges, limits). The loop writes it into `lineage.json` and the `generations.jsonl` row as `topology`, without interpreting it.
- New config key `[experiment] arm` (`seed | fixed:<shape> | overseer | null`), recorded in `run_meta.json` and `summary.json`.
- `run_meta.json` records the sha256 of `hive-team.ts`. It is part of the measuring instrument (P13).

### 6. Overseer surface

- **VALVES.md.** A new first section, "Topology: who does the work" (P11, matching Deep Agents' heading): the `team.toml` schema with every limit, its range and why; the role file format; the derived shapes; what each team tool does and returns; the coupling rule; that every agent shares the call cap, timeout and model; that helpers get built-ins only; that helper failures return as tool errors except `model_mismatch`, `load_failed` and `team_violation`; the shared workdir; a pointer to the presets as worked examples. Update the Files table and "How a run is judged / child agents". The `describe_valves` test gains the new headings.
- **surface.py.** Lock rows: helper isolation flags, `--offline`, `--thinking`, `--system-prompt ""` (isolation / P3); `--no-session` locked off for helpers (P6); `--mode rpc` not exposed; `models.json` `headers` (P12 attribution). `test_pi_surface.py` then requires each to be rendered in VALVES.md.
- **EXTENSIONS_API.md / `PI_LIFECYCLE`.** Candidate extensions may not create agents or register team tools; use `team.toml`.
- **`scopes/topology.md`.** Rewritten for Pi: the scope owns `team.toml` and creating or removing `agents/<role>.md` (with a starter prompt). Evidence to cite: `team_summary.json`, the `team` block, `by_agent` cost, refusals, turn or time limits hit, truncated results, high coordination share, idle peers. Adding the first `team.toml` turns a single agent into a team and must cite evidence (ran out of context, skipped verification, mixed concerns). Every extra agent costs tokens; the gain must beat the noise.
- **`scopes/single_agent.md`.** May edit existing role bodies; leaves `team.toml` and the set of role files alone.
- **Scope enforcement (D15).** `scope_paths()` on the adapter contract; `out_of_scope` status in the loop.
- **Attempt evidence.** Copy `team/`, `team_summary.json` and `children/*/` into the brief so citations can point at child traces. Check the 50 MB evidence cap against team traces (an open CLAUDE.md follow-up).

### 7. Experiment arms

For each 50-task suite S in `bug_fix`, `python_functions`, `workspace_questions`:
- Existing `experiments/pi-<S>.toml` (overseer) and `pi-<S>-null.toml` gain `arm` and `scopes = ["topology", "single_agent"]` (the null arm uses the same scopes, P9).
- New `experiments/pi-<S>-team-{manager-worker,hierarchical,peer}.toml` (and `-self-decomposing` if built): `seed_candidate = "../harnesses/pi-team-<shape>"`, `[loop] generations = 0` (seed on search, then held-out once, with full `run_meta`; config.py allows 0), `arm = "fixed:<shape>"`.
- Every arm of S shares `[model]`, `[agent]` (including `timeout_s`), `[suite]`, `trials_per_task`, `max_model_calls_per_trial` and `[execution] backend = "docker"` (D8). A test enforces that arm configs differ only in name, seed, arm, generations and scopes.
- `hive noise` per arm (single seed and each team) on at least one suite. Compare an arm with the seed using the larger of the two MDEs.
- A climb seeded from a fixed team is an optional extra arm, labelled separately from the §6.3 HIVE arm.
- Optional compute-matched control if a team wins by a lot: the single agent with extra calls spent on a self-check, at the team's mean spend.

## Review flaws and how they are resolved

| Flaw raised | Resolution |
|---|---|
| Plan or runtime in the writable agent dir can be rewritten to drop isolation flags or `--no-session` | D5: plan in `HIVE_TEAM` env, runtime mounted read-only as a single file |
| Limit counters in a writable mount can be reset by `bash` | D13: counters are advisory; the controller counts agents from the gateway ledger and session files after the run; a violation errors the trial as `team_violation` |
| `process.execPath + argv[1]` can't be compiled in Python | Python compiles the argv tail; TS prefixes the binary, which is the same pinned binary as the parent |
| Peer-to-peer was synchronous request/reply via unverified `--continue` | D7: concurrent peers with file mailboxes; `--continue` not used |
| RPC peer router is the riskiest, least verifiable piece | Dropped (D7) |
| Blocking `read_messages` burns the call cap while peers wait | The wait happens inside the tool, polling the filesystem; one model turn per delivery or per `wait_s` timeout (up to `read_wait_max_s`) |
| Shared 50-call cap starves teams | D8: one raised cap for every arm, set after the seed noise run |
| No comparability guard, self-reported latency, no per-task consistency | Arm-config test (§7), controller wall clock (D16), per-task sd and flips in `report.json` (§5) |
| Self-decomposing needs a self-edge exception | Validation rule 7 allows a delegate self-edge; depth bounds it |
| Per-role extensions widen load and trust surface | D9: helpers get built-ins only in v1 |
| `pi_bin: "pi"` unpinned on the host | Binary comes from the parent's own `execPath`/`argv[1]` |
| Wrong suite names | Arms use `bug_fix`, `python_functions`, `workspace_questions` |
| Scope creep (`events.jsonl`, `hive compare`) | Out of scope here; listed below |

## Implementation plan

Each step lands with its own tests, written first (red, then green). All offline; no paid model calls until step 12.

1. **Spec, docs, follow-ups.** This file; FOUNDING_PRINCIPLES §5.5 (TOML v1, derived shape, `main` entry), §6.3 (arm labels); a CLAUDE.md follow-up row.
   Files: `tasks/pi-team-topologies.md`, `docs/FOUNDING_PRINCIPLES.md`, `CLAUDE.md`.
2. **Gateway attribution and timing, proven with real Pi.** `GatewayCall.agent/started_at/duration_s/request_id`; `models.json` header; `HIVE_AGENT=main` in container and host env; a scripted response queue in `FakeOpenAIUpstream`.
   Files: `hive/gateway/gateway.py`, `hive/agents/pi/adapter.py` (`gateway_models_json`, `CONTAINER_ENV`, `trial_environment`), `tests/fakes/fake_openai_upstream.py`, `tests/test_gateway.py`, `tests/test_pi_adapter.py`.
   Tests first: `records_agent_label_from_header`, `sanitizes_bad_label`, `missing_label_is_unattributed`, `does_not_forward_agent_header_upstream`, `records_call_start_and_duration`, `records_request_id`, `models_json_carries_agent_header`, `real_pi_sends_env_resolved_agent_header` (skips without pi 0.75.3).
3. **Controller records.** `by_agent` and `unattributed_calls` in `outcome.json`; controller-measured wall clock; per-task sd and flips in `report.json`; optional neutral `team`/`coordination` fields on the contracts.
   Files: `hive/contracts.py`, `hive/evaluate.py`, `tests/test_evaluate.py`.
   Tests first: `per_agent_usage_from_ledger`, `controller_measures_trial_wall_clock`, `report_has_per_task_sd_and_flips`, `single_agent_report_has_no_coordination_block`.
4. **Team parser and validator.** Validation rules 1-12 and shape derivation.
   Files: `hive/agents/pi/team.py` (new), `hive/agents/pi/adapter.py` (layout ~180-183, `PiLayout` ~260-270, `read_layout` ~282-312, `validate` ~1039-1052, forbidden calls ~928-944), `tests/test_pi_team.py` (new).
   Tests first: `rejects_agents_dir_without_team_file`, `rejects_unknown_team_key`, `rejects_role_without_prompt_file`, `rejects_orphan_agents_md`, `rejects_reserved_role_names`, `rejects_unreachable_role`, `rejects_delegate_edge_into_main`, `rejects_cycle_other_than_self_edge`, `rejects_role_both_delegate_target_and_peer`, `rejects_limits_out_of_range`, `rejects_team_tools_in_valves_or_role_tools`, `rejects_extension_registering_team_tool`, `rejects_create_agent_session_in_extension`, `derives_each_shape`.
5. **Compile and wire, stub runtime.** `compile_team` → `TeamPlan`; `PiAgent.team`; main's `-e` and team tools; `HIVE_TEAM`, `HIVE_TEAM_DEPTH`, `HIVE_TEAM_DEADLINE_MS` env; read-only single-file mount; `child_timeout_s` check; a stub `hive-team.ts` that only registers tools.
   Files: `hive/agents/pi/team.py`, `hive/agents/pi/adapter.py` (build ~1054-1114, `PiAgent` ~1155-1247, container ~1290-1307), `hive/agents/pi/team/hive-team.ts` (new), `tests/test_pi_team.py`, `tests/test_pi_adapter.py`.
   Tests first: `no_team_candidate_argv_is_byte_identical` (golden), `build_adds_team_tools_and_runtime_to_main`, `child_argv_has_isolation_flags_thinking_offline`, `child_argv_has_no_model_and_no_no_session`, `leaf_role_argv_has_no_runtime_extension`, `team_env_reaches_container_env`, `runtime_mounted_read_only_and_passes_forbidden_mount_check`, `rejects_child_timeout_not_below_trial_timeout`.
6. **Delegation runtime.** Spawn, binary prefix, slots, concurrency, fan-out, turn limit, deadline, abort, truncation, tee, per-process logs, `appendEntry`.
   Files: `hive/agents/pi/team/hive-team.ts`, `tests/fakes/fake_pi_child.mjs` (new; emits canned events, can sleep or exceed turns), `tests/node/hive_team.test.ts`, `tests/test_team_runtime.py` (runs `node --test`, skips without Node ≥ 22.6).
   Tests first: `delegate_single_returns_last_assistant_text`, `parallel_respects_max_concurrent`, `refuses_fanout_over_limit`, `refuses_beyond_depth`, `slot_files_cap_agents_across_processes`, `child_turn_limit_kills`, `child_deadline_kills_before_trial_deadline`, `truncates_result_with_marker`, `writes_spawn_and_end_records_with_parent_links`, `child_load_failure_is_recorded`.
7. **Trace interpretation and the post-run checks.** Team logs, `.MISSING`, `unregistered_child`, usage over all agents, token classes, `team_summary.json`, `hive:team` load check, `team_violation`.
   Files: `hive/agents/pi/adapter.py` (`interpret_run` ~1421-1500, `load_report_of` ~1600-1646, usage ~1444-1448), `hive/extensions.py`, `hive/evaluate.py`, `tests/fixtures/pi_team/`, `tests/test_pi_adapter.py`, `tests/test_evaluate.py`.
   Tests first: `reads_team_logs_into_agent_records`, `registered_child_without_session_gets_missing_marker`, `unregistered_child_session_is_team_violation`, `too_many_agent_labels_is_team_violation`, `child_on_other_model_is_model_mismatch`, `usage_sums_all_agents`, `classifies_coordination_work_answer_tokens`, `hive_team_load_failure_is_harness_load_error`.
8. **Peer runtime.** Standing peers started at main's first turn; mailboxes; `send_message`, `read_messages` (in-tool wait); `STOP` and grace kill.
   Files: `hive/agents/pi/team/hive-team.ts`, `tests/node/hive_team.test.ts`, `tests/fakes/fake_pi_child.mjs`.
   Tests first: `mailbox_send_read_roundtrip`, `send_to_all_fans_out`, `read_messages_waits_without_model_turns`, `stop_sentinel_terminates_read_messages`, `peers_killed_after_grace_are_terminated_by_entry_end`.
9. **Real-Pi team smoke (no paid calls).** Real main + real child through `ModelGateway` → `FakeOpenAIUpstream`: main calls `delegate`, the child answers, main answers.
   Files: `tests/test_pi_adapter.py`, `tests/fakes/fake_openai_upstream.py`.
   Tests first: `real_pi_team_delegates_through_gateway_with_labels` (both labels in the ledger, child session in trace, no token in trace, status completed), `real_pi_peer_message_roundtrip`.
10. **Overseer surface and run records.** VALVES.md topology section first; surface rows; extension guide note; scope files; `scope_paths` and `out_of_scope`; `describe_topology` into lineage and rows; `[experiment] arm`; runtime hash in `run_meta`; team traces in attempt evidence.
    Files: `hive/agents/pi/VALVES.md`, `hive/agents/pi/surface.py`, `hive/agents/pi/EXTENSIONS_API.md`, `hive/overseers/claude_code/scopes/{topology,single_agent}.md`, `hive/loop.py`, `hive/candidate.py`, `hive/config.py`, `tests/test_pi_surface.py`, `tests/test_pi_adapter.py`, `tests/test_loop.py`.
    Tests first: `valves_md_lists_topology_first`, `surface_locks_rendered`, `topology_scoped_child_editing_system_md_is_out_of_scope`, `describe_topology_written_to_lineage_and_row`, `arm_recorded_in_run_meta_and_summary`, `run_meta_records_team_runtime_hash`.
11. **Seeds and arms.** The three (or four) team harnesses, committed before any scored run; per-suite arm configs; the same raised cap everywhere; the fairness test.
    Files: `harnesses/pi-team-{manager-worker,hierarchical,peer,self-decomposing}/`, `experiments/pi-<S>-team-*.toml`, `experiments/pi-<S>.toml` and `-null.toml`, `tests/test_pi_adapter.py`, `tests/test_experiments.py` (new).
    Tests first: `each_team_seed_validates_and_has_expected_shape`, `suite_arm_configs_differ_only_in_name_seed_arm_generations_scopes`.
12. **Docker smoke, then paid runs (needs `OPENAI_API_KEY`).** One containerized trial per preset (child calls reach only `hive-egress`); seed calibration; `hive noise` for the seed (confirms it never reaches the raised cap) and each team; fixed-arm runs; scoped climbs with null; held-out once; the week-8 tables and the reward-vs-cost frontier.
    Files: run outputs only, plus a docker-marked test in `tests/test_pi_adapter.py`.

## Open questions (decisions for Morgan)

**Answered by Morgan, 2026-12-07:**
- **Call cap: 150 for every arm.** That covers the single seed, the null arm, the overseer arm and every team arm. It applies once the seed's noise run confirms the single agent never reaches the cap. Until then the existing climb configs keep 50; the switch is one commit across all of a suite's arms.
- **Team arms run on `bug_fix` first.** We measure the team cost multiplier there, then decide on the other two suites within the $20 OpenAI cap. Configs for all suites are still created.
- **The self-decomposing team is included** as a fourth arm. It runs if the budget allows.


1. **The shared call cap value.** Default here: raise `max_model_calls_per_trial` for every arm together, to 150, once the seed's noise run confirms the single agent never hits it. Confirm the number, or prefer keeping 50 everywhere (cheaper, but likely starves teams)?
2. **Which suites get the team arms.** Every team arm on all three suites costs roughly 3 teams × 3 suites × (search + held-out trials) × k × the team cost multiplier. Default: all three fixed teams on `bug_fix` first, then decide from the measured multiplier whether to run the other two suites. Agree?
3. **Self-decomposing arm.** §6.3 lists it; it is cheap to add (one role, a self-edge). Build it as a fourth arm, or leave it out to save budget?

## Out of scope

- Per-worker git worktrees for parallel workers (the first thing real traces may show is needed).
- Per-role candidate extensions and skills for helpers (D9).
- RPC peers and a message router (D7).
- Compiling `team.toml` for Deep Agents and Strands; only `describe_topology` and the neutral report fields are shared now.
- ATIF `trajectory.json` export (still deferred; `team/log-*.jsonl` plus `appendEntry` are the interim parent links).
- An append-only `events.jsonl` run log, incremental `spent_usd`, and a `hive compare` command. These belong with the run-console work ([run-console.md](run-console.md)).
- Valve diversity and the lower-bound selection rule (deferred elsewhere). Scaling the promotion margin by scope count stays an open follow-up ([harness2-adoptions.md](harness2-adoptions.md) §2) and matters more once scoped climbs are the plan.

## Progress log

- 2026-12-07: Read-only survey of the Pi adapter, Pi 0.75.3's extension API and subagent example, the Deep Agents and Strands topology surfaces, the founding principles and the run records. Three designs were drafted and reviewed. This spec takes the minimal locked-extension design as the base and grafts in: gateway attribution built first and proven on real Pi, derived shapes, pre-registered seeds, the arm-config fairness test, controller wall clock and per-task consistency (from the measurement-first design); the deadline reserve, per-child turn limits, `describe_topology` in lineage and controller scope enforcement (from the declarative design). Peers changed from synchronous `--continue` messaging to concurrent file-mailbox peers. In-container limit counters are now advisory, with a post-run `team_violation` check. Nothing built yet; next is step 1.
- 2026-12-07: Step 1 (docs). `docs/FOUNDING_PRINCIPLES.md` §5.5: the candidate tree lists `team.toml` and `agents/<role>.md`; the v0 `topology.yaml` sketch is replaced by `team.toml` schema v1 in TOML (D1), with `main` as the fixed entry (D3), the shape derived from the edges with the six shape names (D4), structure-vs-words split matching the two scopes (D15), shared model/timeout/cap and kept helper traces, and v0's `coordination` block folded into prompts (termination is always `main`'s). §6.3: the arm table gains a Label column (`seed`, `fixed:<shape>`, `overseer`, `null`), plus notes that `[experiment] arm` is recorded in `run_meta.json` and `summary.json`, that fixed teams are pre-registered (D14), that every arm of a suite shares model, timeout, suite, k, call cap and backend (D8), and that a climb seeded from a fixed team is a separately labelled extra arm. No tests: the step lists none and the change is prose only. Observed full suite: `1 failed, 2195 passed, 185 skipped, 19 deselected`; the one failure is pre-existing and unrelated (`test_task_passes_the_authoring_checks[workspace_questions/server_build_wirefmt_version]`: the repo `.gitignore` line `jobs/` ignores that task's fixture `files/packages/jobs/`, so `packages/jobs/pyproject.toml` was never committed and `reference.py` fails on a fresh checkout). Deviations: (a) CLAUDE.md not edited (another session owns it); the intended follow-up row is: `| Pi team topologies: steps 2-12 (gateway attribution, team.toml validator and compiler, hive-team.ts runtime, team_violation check, VALVES topology section, fixed team seeds and arm configs; paid runs need OPENAI_API_KEY) | pi adapter, gateway, evaluate, loop | [pi-team-topologies.md](tasks/pi-team-topologies.md) |`. (b) Left for later steps: §4 still says Pi multi-agent work "starts from the reference subagent extension"; under D6 HIVE writes its own `hive-team.ts`, so that sentence should be reworded when the runtime lands (step 6). (c) Found, not fixed: the `jobs/` gitignore rule above should be anchored (`/jobs/`) and the missing fixture restored, in its own change.
- 2026-12-07: Step 2 (gateway attribution and timing). `GatewayCall` gains `agent` (the `x-hive-agent` header, kept only if it fully matches `[A-Za-z0-9_#-]{1,64}`, else `None`), `started_at` (ISO 8601 UTC, when the request reached the gateway), `duration_s` (to the end of the reply or refusal) and `request_id` (the provider's relayed `x-request-id`). Every ledger entry is now built by one `_InFlight.call(...)`, so refused calls, gateway errors and calls still running at close carry the label and start too (`duration_s` is `None` for `in_flight_at_close`; `request_id` is `None` for anything never forwarded). The label is read at admission and never forwarded upstream (upstream headers were already built fresh). `gateway.json` picks the four keys up through `asdict`; existing keys unchanged, `hive/evaluate.py` untouched. Pi: `gateway_models_json` adds `"headers": {"x-hive-agent": "HIVE_AGENT"}`; `CONTAINER_ENV` and `trial_environment` set `HIVE_AGENT=main`. `FakeOpenAIUpstream` gains a scripted reply queue (`upstream.script(ScriptedReply(text=..., tool_calls=((name, args), ...), when=...))`, `scripted_left`), rendered for chat and responses, streamed or not, including function-call stream events; error scenarios consume nothing. Tests written first and seen failing for the expected reason (missing fields / constant / behaviour), then green. Added in `tests/test_gateway.py`: `test_records_agent_label_from_header`, `test_sanitizes_bad_label` (6 cases), `test_a_label_of_64_allowed_characters_is_kept`, `test_missing_label_is_unattributed`, `test_the_label_changes_neither_the_call_limit_nor_the_trial`, `test_does_not_forward_agent_header_upstream`, `test_records_call_start_and_duration`, `test_a_call_still_running_at_close_has_a_start_but_no_duration`, `test_records_request_id`, `test_the_ledger_written_by_the_controller_carries_the_new_fields`, `test_scripted_replies_are_served_in_order_then_the_default`, `test_a_scripted_tool_call_streams_as_function_call_events`, `test_scripted_tool_calls_on_chat_completions`, `test_a_scripted_reply_with_when_waits_for_a_matching_request`; in `tests/test_pi_adapter.py`: `test_models_json_carries_agent_header`, `test_host_run_labels_pi_as_main_over_an_inherited_label`, `test_host_run_without_an_endpoint_also_labels_pi_as_main`, `test_container_env_labels_pi_as_main`, `test_real_pi_sends_env_resolved_agent_header` (real pi 0.75.3, ran, not skipped: a scripted `ls` tool call then text, two calls both labelled `main` although the shell had `HIVE_AGENT=inherited-label`, label absent upstream). Updated: `test_chat_non_streaming_is_relayed_and_billed` (compares with the new fields), `test_gateway_run_points_the_experiments_provider_at_the_endpoint_with_the_token` (expects the header). Docker: `test_a_pi_trial_runs_in_its_container_through_evaluate` now also asserts every call in `gateway.json` is labelled `main`; observed `1 passed` with `-m docker`. Observed targeted: `tests/test_gateway.py tests/test_pi_adapter.py` 402 passed, 2 skipped (the two real-SDK venv tests). Observed full suite: `1 failed, 2219 passed, 185 skipped, 19 deselected` (the same pre-existing `server_build_wirefmt_version` fixture failure as step 1; +24 passing tests). Deviations: (a) the header name is `AGENT_LABEL_HEADER` in `hive/contracts.py` (not in the step's file list) so the gateway and every adapter share one constant without the adapter importing the gateway. (b) `HIVE_AGENT=main` is also set on host runs without an endpoint and always overrides an inherited value, so a nested HIVE never mislabels its main. (c) Scripted replies route by body text (`when`), not by agent label, because the gateway deliberately strips the label before the upstream; step 9 can route a child by its `Task from <caller>` text. (d) Found for step 7: a Pi process whose `HIVE_AGENT` is unset sends the literal `HIVE_AGENT` (Pi's `env || value` fallback), which passes sanitization; the D13 label count should treat that literal as one more distinct agent (it does by construction) and the summary may want to name it as "unlabelled process".
- 2026-12-07: Step 3 (controller records). `hive/contracts.py`: framework-neutral `TeamAgent` (agent_id = the label its calls carry, role, parent, depth, status, wall_clock_s) and `TeamRecord` (shape, agents, coordination/work/answer tokens, messages, refusals); `AgentResult.team` (default `None`). `hive/evaluate.py`: `GatewaySummary` gains `by_agent {label: AgentCallSummary(calls, input/output/cache_read/cache_write tokens, cost_usd, duration_s)}` (sorted by label) and `unattributed_calls`, so both land in `outcome.json`'s `gateway` block; older summaries load with `{}` / 0. `TrialOutcome` gains `controller_wall_clock_s` (D16: measured from before the grant and sandbox open to after both close, grading excluded; `None` for a `workspace_error` that never ran, and for older outcomes) and `team`. A team run's outcome gets a `team` block: the record plus derived `agents_spawned` (helpers, main excluded), `max_depth`, per-agent calls/tokens/cost joined from `by_agent` on the label (`None` without a gateway), `coordination_token_share` with a `coordination_token_share_basis` string saying it is a session estimate, `unattributed_calls`, `parallelism` (Σ agent wall / controller wall). The result's team is validated like the load report (wrong type, negative counts, NaN wall → `agent_error` "malformed result", spend still billed; lists normalized to tuples). `TaskOutcome` gains `sd` (sample stdev of rewards with errored as 0; `None` below two trials) and `flips` (the `hive noise` definition); `report.json` gains per-task `sd`/`flips`, `n_flipping_tasks`, `flip_rate`, `limit_reached_rate` (gateway runs only) and `coordination` (team runs only: `n_team_trials`, `mean_agents_spawned`, `mean_max_depth`, `tokens_per_agent_call`, `coordination_token_share` + basis, `cost_by_role`, `unattributed_calls`, `mean_parallelism`). Single-agent outcomes and reports write no `team`/`coordination` key; every existing key is unchanged. Tests written first and seen failing for the expected reason (import errors for the new types, then 22 failures on missing attributes/keys), then green. Added in `tests/test_evaluate.py`: `test_report_has_per_task_sd_and_flips`, `test_a_task_with_one_trial_has_no_sd_and_does_not_flip`, `test_report_has_the_call_limit_rate_when_a_gateway_was_used`, `test_report_without_a_gateway_has_no_call_limit_rate`, `test_controller_measures_trial_wall_clock`, `test_the_controller_wall_clock_covers_the_run_not_the_grading`, `test_the_controller_wall_clock_is_measured_when_the_run_raises`, `test_a_trial_that_never_ran_has_no_controller_wall_clock`, `test_outcomes_written_before_the_controller_clock_still_load`, `test_per_agent_usage_from_ledger`, `test_a_refused_call_counts_against_its_agent_with_no_usage`, `test_gateway_summaries_written_before_attribution_still_load`, `test_a_team_record_reaches_the_outcome_with_ledger_usage_per_agent`, `test_a_team_record_without_a_gateway_has_no_per_agent_calls`, `test_a_team_record_given_as_lists_is_recorded_as_tuples`, `test_a_malformed_team_record_makes_the_trial_an_agent_error` (5 cases), `test_single_agent_report_has_no_coordination_block`, `test_team_report_has_a_coordination_roll_up`; `model_call` gained an `agent=` label; `test_usage_and_cost_come_from_the_ledger_not_the_adapter` now expects `unattributed_calls=2`. Observed targeted: `tests/test_evaluate.py` 190 passed; with `test_evaluate_sandbox`, `test_noise`, `test_loop`, `test_cli` 407 passed. Observed full suite: `1 failed, 2241 passed, 185 skipped, 19 deselected` (the same pre-existing `server_build_wirefmt_version` fixture failure; +22 passing). Deviations: (a) the agent's self-reported `wall_clock_s` keeps its key and meaning; the controller's clock is the new key `controller_wall_clock_s` (additions only, the console reads the old key); week-8 latency must read the new one. (b) `limit_reached_rate` is top-level in `report.json` for every gateway run, not inside `coordination`, because D8 needs it per arm including the single-agent seed and null arms, which have no coordination block. (c) `by_agent` also carries cache-read and cache-write tokens: the ledger's `input_tokens` excludes cached input, so the five listed fields would undercount tokens per call. (d) Per-agent calls, tokens and cost are not in `TeamRecord`; they are joined from the ledger when the outcome is written, so the ledger stays the one cost source (P12). `coordination` and the team block's derived numbers are computed, like the report's other aggregates, and ignored on load. (e) In the roll-up a ledger label no team agent carries (for example the literal `HIVE_AGENT` an unlabelled Pi process sends, step 2 (d)) is grouped under role `unregistered`. (f) The D13 `team_violation` check stays in step 7, as planned.
- 2026-12-07: Step 4 (team parser and validator). New `hive/agents/pi/team.py`: `read_team(root, role_files)` parses `team.toml` with `tomllib` into a frozen `Team` (roles sorted by name, each with description, built-in tools and its `agents/<role>.md` path; edges in file order; `TeamLimits` with the spec example's values as defaults; derived `shape`) plus every problem, rules 1-9; `derive_shape(edges)` (D4); constants `TEAM_TOOLS`, `PI_BUILTIN_TOOLS` (read, bash, edit, write, grep, find, ls), `RESERVED_ROLE_NAMES`, `LIMIT_RULES` (default, range and reason per limit, ready for VALVES.md in step 10). `hive/agents/pi/adapter.py`: `team.toml` and `agents/` join `ALLOWED_TOP_LEVEL` / `DIRECTORIES`; `read_layout` collects `agents/*` and fills the new `PiLayout.team` and `PiLayout.roles` (both defaulted, so nothing else changes); `valve_problems` rejects team tools in `[valves].tools`; new `agent_building_problems` (rule 11: a literal `registerTool` name that is a team tool, or `createAgentSession` named in code outside comments and strings or as a whole string literal; `extension_tool_problems` now skips team names so they are reported once); `missing_reference_problems` gets `REFERENCED_DIRECTORIES = (extensions, skills, agents)` (rule 12). No-team candidates validate exactly as before (`pi-baseline` checked by a test). Tests written first and seen failing for the expected reason (`ModuleNotFoundError: hive.agents.pi.team`), then green. Added `tests/test_pi_team.py` (84 cases), including every named test: `test_rejects_agents_dir_without_team_file`, `test_rejects_unknown_team_key` (top-level, role, edge, limits), `test_rejects_role_without_prompt_file`, `test_rejects_orphan_agents_md`, `test_rejects_reserved_role_names` (8), `test_rejects_unreachable_role`, `test_rejects_delegate_edge_into_main`, `test_rejects_cycle_other_than_self_edge`, `test_rejects_role_both_delegate_target_and_peer`, `test_rejects_limits_out_of_range` (12), `test_rejects_team_tools_in_valves_or_role_tools` (3), `test_rejects_extension_registering_team_tool` (3), `test_rejects_create_agent_session_in_extension` (import, member call, string literal), `test_derives_each_shape` (7); plus the reverse of rule 1, schema and bad TOML, malformed role names, empty prompt, non-`.md` or nested files in `agents/`, `agents` as a file, description and tools checks, unknown endpoint, duplicate edges (a message edge written both ways is one edge), unknown mode, message self-edge, main without an edge, a peer written as `from` still reaching main, the allowed self-edge, peers vs `max_concurrent` / `max_agents_total`, depth vs `max_depth`, the spec's example limits, a comment mentioning `createAgentSession`, rule 12 both ways, the layout carrying team, roles and shape. Observed targeted: `tests/test_pi_team.py` 84 passed; with `test_pi_adapter`, `test_pi_surface`, `test_pi_reference`, `test_extensions`, `test_references` 334 passed. Observed full suite: `1 failed, 2325 passed, 185 skipped, 19 deselected` (the same pre-existing `server_build_wirefmt_version` fixture failure; +84 passing). Deviations and choices the spec left open: (a) role `tools` is required (an empty list is allowed); there is no default, so a helper's tool set is always written down. (b) `[limits]` and each key in it are optional, defaulting to the spec example. The spec gives no ranges for `child_timeout_s` and `max_result_chars`; they are 1..86400 and 1..1000000 here, and `child_timeout_s`'s real upper bound is rule 10 at build (step 5). (c) Added to rule 9: a role whose longest delegate chain from main is deeper than `max_depth` is rejected, because the runtime withholds `delegate` at `max_depth` and that role could never start (a stale-limit trap like the stale tool list the coupling rule prevents). (d) Rule 6's "main has ≥ 1 out-edge" counts a message edge written `from = "<peer>", to = "main"`, since message edges are two-way. A message edge from an agent to itself is rejected. (e) `self-decomposing` is derived only for exactly `main -> R` plus `R -> R`; any other graph with a self-edge is `mixed`. (f) Rule 11 lives in `adapter.py` (`agent_building_problems`), not `team.py`, because it reuses the adapter's source scanner and `team.py` must not import the adapter; any reference to `createAgentSession` in code (including an import) counts, not only a call. (g) `PI_FORBIDDEN` (the rendered extension guide) does not list the new rule yet; that belongs with the EXTENSIONS_API.md note in step 10. (h) Until step 5, `build()` accepts a valid team candidate and runs only `main`; nothing runs team candidates yet. (i) Heads-up for step 5: the spec puts the runtime at `hive/agents/pi/team/hive-team.ts`, a `team/` directory next to the `team.py` module. Python still imports `team.py` (a directory without `__init__.py` loses to a module), but a different directory name (for example `hive/agents/pi/runtime/`) would avoid the confusion.
- 2026-12-07: Step 5 (compile and wire, stub runtime). `hive/agents/pi/team.py`: frozen `AgentPlan` (name, whole `--tools` list, sorted `delegates` and `peers`, description, `argv` tail, `leaf_argv`) and `TeamPlan` (shape, limits, resolved `runtime` path, `main`, `roles` sorted by name; `role(name)`; `to_json()` compact with sorted keys, `schema = 1`, the `HIVE_TEAM` value); `compile_team(team, *, head, thinking, main_tools, trial_timeout_s)`; `team_environment(plan, deadline_ms)`; constants `TEAM_RUNTIME`, `ENV_TEAM_PLAN`/`ENV_TEAM_DEPTH`/`ENV_TEAM_DEADLINE_MS`, `TEAM_DEADLINE_RESERVE_S = 20`. A helper's tail is `<head> --thinking <L> --tools <role tools + team tools> --system-prompt "" --append-system-prompt <agents/role.md> [-e <runtime>]`, where `head` (`--mode json -p`, isolation flags, `--offline` when set) is the very list main's argv starts with, so the two can't drift; never `--model`, `--no-session` or `--session-dir`. `-e` only when the role has team tools; a role with no tools at all gets `--no-tools`, like main. `hive/agents/pi/adapter.py`: `build` compiles a team candidate, appends main's team tools to its tools (even after `tools = []`, giving `--tools delegate`) and `-e <runtime>` after the candidate's own extensions (the runtime is not added to `PiAgent.extensions`, so the candidate's load report is unchanged); rule 10 raises `ValueError` from `build`; `PiAgent.team`; host and container env gain `HIVE_TEAM`, `HIVE_TEAM_DEPTH=0` and `HIVE_TEAM_DEADLINE_MS` (epoch ms: `time.time()` at run start + `timeout_s` - 20 s) over anything inherited; the container mounts the runtime read-only as a single file. No-team candidates: no plan, no env, no mount, argv unchanged. New `hive/agents/pi/team/hive-team.ts` (stub, imports only `node:process`): reads the plan, its role from `HIVE_AGENT` (`main` or `<role>-<n>`) and depth, registers `delegate` (enum of its delegate edges, `maxItems = max_fanout`, plain JSON schema) below `max_depth`, and `send_message` / `read_messages` when it has peers; executing any of them throws (error tool result) until step 6/8; a missing or bad plan throws at load. Tests written first and seen failing for the expected reason (`ImportError: TEAM_RUNTIME`; `KeyError: 'HIVE_TEAM'`), then green, except the golden test, which is a regression guard: its fixture `tests/fixtures/pi_no_team_argv_golden.json` was recorded from the unchanged adapter at 7f6adb7 (options of four candidate forms, the full host argv, container argv, env and mounts, temp paths normalized) and it passed before and after. Added in `tests/test_pi_team.py`: `test_no_team_candidate_has_no_plan`, `test_build_adds_team_tools_and_runtime_to_main`, `test_main_with_message_edges_gets_the_message_tools_and_no_delegate`, `test_main_with_no_tools_valve_still_gets_its_team_tools`, `test_the_runtime_loads_after_the_candidates_own_extensions`, `test_child_argv_has_isolation_flags_thinking_offline`, `test_child_argv_follows_mains_flags_up_to_the_model`, `test_child_argv_has_no_model_and_no_no_session` (4 shapes), `test_leaf_role_argv_has_no_runtime_extension`, `test_a_self_decomposing_role_has_a_leaf_form_without_delegate`, `test_peers_keep_their_message_tools_and_runtime_at_any_depth`, `test_a_role_with_no_built_in_tools_gets_only_its_team_tools`, `test_rejects_child_timeout_not_below_trial_timeout`, `test_the_plan_json_carries_everything_the_runtime_reads`, `test_the_stub_runtime_imports_only_node_builtins`; in `tests/test_pi_adapter.py`: `test_no_team_candidate_argv_is_byte_identical` (golden), `test_team_env_reaches_container_env`, `test_team_env_reaches_the_host_run`, `test_runtime_mounted_read_only_and_passes_forbidden_mount_check`, `test_a_no_team_container_run_mounts_no_runtime_and_sets_no_team_env`, `test_real_pi_loads_the_team_runtime_and_offers_its_tools` (real pi 0.75.3 through `ModelGateway` → `FakeOpenAIUpstream`, ran, not skipped: main loads the stub from the env plan and the first request offers exactly `read` and `delegate`, with `to` enum `["worker"]` and `maxItems` = `max_fanout`). `tests/fakes/fake_pi.py` also records every `HIVE_TEAM*` variable. Observed targeted: `tests/test_pi_team.py` 102 passed; with `test_pi_adapter`, `test_pi_surface`, `test_sandbox` 429 passed. Observed full suite: `1 failed, 2349 passed, 185 skipped, 19 deselected` (the same pre-existing `server_build_wirefmt_version` fixture failure; +24 passing). Docker path not run (no docker-marked test added; the containerized team smoke is step 12). Deviations: (a) `compile_team` takes the parsed `Team` plus `head`, `thinking`, `main_tools` and `trial_timeout_s`, not `(layout, model, settings)`: `team.py` must not import the adapter (step 4 (f)), and passing main's own leading flags is what keeps helper isolation flags identical to main's. (b) Each role has two compiled forms, `argv` and `leaf_argv`. The spec says a child at `max_depth` never gets `-e hive-team.ts`, but only the runtime knows a child's depth; a self-edge role (and only it, after step 4 (c)) can sit at `max_depth` with a delegate edge, so the runtime will start `leaf_argv` there (no `delegate`; no runtime unless message tools remain), and `--tools` never names a tool nobody registers. (c) "`-e` only if the role has out-edges" is read as "only if the role has team tools": message edges are two-way, so a peer written as `to` still needs the runtime. (d) Main's and helpers' `delegates`/`peers` are sorted, not in file order, so `HIVE_TEAM` and the `delegate` enum are stable under edge reordering. (e) Main's `-e <runtime>` goes after the candidate's own `-e` files and before skills. (f) The runtime stays at the spec's `hive/agents/pi/team/hive-team.ts` (step 4 (i) suggested `runtime/`); a directory without `__init__.py` loses to `team.py` on import, and tests import `hive.agents.pi.team` fine. (g) An inherited `HIVE_TEAM*` variable is left alone on a no-team host run (main loads no runtime, so nothing reads it), to keep the no-team environment exactly as before. (h) For step 7: a failed load of the runtime currently shows up through the existing unexpected-path rule, not yet as extension `hive:team`.
