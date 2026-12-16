# Pi candidate: what you may edit

A Pi candidate is a directory. HIVE runs it with the Pi coding agent (`pi --mode json -p`), one
fresh session per task, with the task's working directory as Pi's working directory. Each run
gets its own empty Pi agent directory holding a `settings.json` (your `settings.json` keys over a
locked block). On a real run, a `models.json` sends every model request to HIVE's model gateway
with a per-trial token, and no provider key is present (an offline run links the user's
credentials instead and has no `models.json`). The gateway fixes the model, its reasoning effort
and its sampling parameters, counts calls and bills the trial, so nothing in the candidate can
change them. Pi's discovery of extensions, skills, prompt templates and context files is switched
off, so the only ones the agent gets are the ones in this directory.

The rule: anything harness-shaped is yours to change. What you can't change is listed under
**Not editable**, each with the principle that locks it.

Every file in the directory is part of the candidate's identity, so anything not listed below is
rejected. Make one isolated change per proposal.

## Topology: who does the work

By default a Pi candidate is one agent, `main`: everything else in this document describes it.
A candidate becomes a **team** by adding two things together: a `team.toml` file (the structure)
and an `agents/` directory with one `agents/<role>.md` per role (the words). Either one without
the other is invalid. Delete both to go back to a single agent.

`main` is always the entry agent. It is today's single agent: `SYSTEM.md`, `APPEND_SYSTEM.md`,
`[valves].tools`, your extensions and skills. There is no `agents/main.md`, and only `main`'s
answer is scored.

```toml
# team.toml
schema = 1                 # required; must be 1

[roles.worker]             # role names: lowercase letter, then [a-z0-9_], at most 32 characters
description = "Implements one well-scoped subtask in the files it is given."   # 1..1000 chars; shown to callers
tools = ["read", "bash", "edit", "write"]   # Pi built-ins only; HIVE adds the team tools

[[edges]]
from = "main"
to = "worker"
mode = "delegate"          # or "message"

[limits]                   # every key optional; defaults shown
max_depth = 1
max_fanout = 3
max_concurrent = 3
max_agents_total = 8
max_turns_per_child = 30
child_timeout_s = 240
max_result_chars = 20000
read_wait_max_s = 120
```

**Role files.** `agents/<role>.md` is the whole role prompt, plain Markdown with no frontmatter.
Every helper runs on Pi's stock system prompt with its role file appended (as `APPEND_SYSTEM.md`
is for `main`). Each role needs its file and each file needs a role; `agents/` holds only `.md`
files. A prompt that names a file under `agents/` must ship it. Reserved names: `main`, `all`,
the team tool names and Pi's built-in tool names.

**Edges.** `delegate`: the caller hands a task to a fresh helper, which runs to the end; its final
text is the tool result. `message`: two standing peers that run at the same time and talk through
mailboxes, in both directions. Every role must be reachable from `main`, and `main` needs at least
one edge. No delegate edge into `main`; no duplicate edges; a role can't be both a delegate target
and a message peer. Delegate cycles are rejected, except a role delegating to itself (a
self-decomposing team), which `max_depth` bounds.

**Limits.** Each is checked against its range when the candidate is validated:

| Key | Range | What it bounds, and why |
|---|---|---|
| `max_depth` | 1..3 | The longest delegate chain below `main`. A helper at the limit gets no team tools. |
| `max_fanout` | 1..8 | Tasks in one `delegate` call; they run at the same time. |
| `max_concurrent` | 1..7 | Helpers running at once in the whole trial. The gateway allows 8 calls in flight and `main` keeps one. Must be at least the number of peers. |
| `max_agents_total` | 1..16 | Helpers started per trial. Must be at least the number of peers. |
| `max_turns_per_child` | 1..200 | A helper past this many turns is stopped (status `turn_limit`). |
| `child_timeout_s` | 1.. (below the task timeout minus 20 s) | Seconds a helper may run (status `timeout`). The 20 s reserve lets `main` still answer after its helpers die. |
| `max_result_chars` | 1..1000000 | A helper's answer is cut here, with a marker, before its caller sees it. |
| `read_wait_max_s` | 1..300 | The ceiling on `read_messages`' `wait_s`. |

**Shapes.** HIVE derives the team's shape from its edges and records it; you never declare it.
`single`: no team. `manager-worker`: delegate edges only, all from `main`. `hierarchical`:
delegate edges only, two or more levels deep. `peer`: message edges only. `self-decomposing`:
one role with a delegate edge to itself. Anything else: `mixed`.

**Team tools.** HIVE adds them to an agent's tools from its edges: `delegate` if it has a delegate
edge out, `send_message` and `read_messages` if it has a message edge. Don't list them in
`[valves].tools` or a role's `tools` (validation rejects it, so a stale list can't switch them off).

- `delegate({tasks: [{to, task}]})`: 1..`max_fanout` tasks, `to` one of the caller's delegate
  targets. Returns one block per task, `## <to> (<agent id>) [status]`, then that helper's final
  text. A status other than `completed` (`error`, `crashed`, `timeout`, `turn_limit`, `aborted`,
  or `refused` with a reason such as "agent limit reached") comes back as a result the caller can react to; it does not end
  the trial.
- `send_message({to, text})`: `to` is a peer or `"all"`. Returns at once.
- `read_messages({wait_s})`: the caller's queued messages; waits inside the tool (not in the model)
  up to `wait_s` seconds, then returns `none`. After `main` ends it returns `terminate: true`.

**Peers.** Standing peers start when `main` starts, with the task text and the names of their
peers. When `main` ends, peers are told to stop; any still running 15 s later are killed and
recorded `terminated_by_entry_end`. Peers are equal in role, but `main` decides when the team is
done.

**What every agent shares.** The model and reasoning effort (helpers never choose a model), the
per-task timeout, and **one call cap for the whole team**: every helper's calls count against the
same per-task limit, and the gateway labels each call with the agent that made it, so the report
shows cost, tokens and time per agent and how much went to coordination. Helpers get Pi built-in
tools only, plus their team tools; your extensions and skills apply to `main` only. All agents
work in the **same working directory**: parallel helpers can overwrite each other's files, so
give each one its own files.

**What ends a trial.** A helper on another model (`model_mismatch`), a helper or HIVE's team
runtime failing to load (`load_failed`, reported as `harness_load_error`), and a `team_violation`:
after the run HIVE counts agents from the gateway's labels and the session files, and more agents
than `max_agents_total + 1`, or a helper session HIVE's runtime never started, scores the trial 0.

**Every extra agent costs tokens.** A team change must beat the noise on score, and the report
puts cost next to it. The fixed team presets in HIVE's repository (`harnesses/pi-team-<shape>/`:
manager-worker, hierarchical, peer, self-decomposing) are worked examples of this format.

## Valves in `candidate.toml` (`[valves]` table)

| Valve | Type | Default | What it does in Pi |
|---|---|---|---|
| `tools` | list of strings | `["read", "bash", "edit", "write"]` | The tool allowlist, passed as `--tools`. Built-in tools are `read`, `bash`, `edit`, `write`, `grep`, `find` and `ls`. A tool registered by one of your extensions is active **only if its name is also listed here**: when an extension calls `registerTool({ name: "..." })` with the name as a string literal, a name missing from this list makes the candidate invalid. A name HIVE can't read from the source (a variable, a computed value, an interpolated template) is not checked, and if it is missing here the tool is silently inactive. An empty list (`[]`) disables every tool. Names must be non-empty and contain no commas. |

No other valve names are accepted. `schema_version` and `agent = "pi"` must stay as they are;
`description` is free text and may be updated to describe the change.

## `settings.json` (Pi's own settings file)

Optional. A JSON object using Pi's own key names (Pi's settings guide is in
`context/reference/docs/settings.md`). Only these keys are accepted; any other key, or a value of
the wrong type, makes the candidate invalid, and the message says why the key is locked.

| Key | Accepts | Pi's default | What it does in a HIVE run |
|---|---|---|---|
| `compaction.enabled` | true or false | `true` | Whether Pi summarizes old context. Pi checks its threshold only when the run ends, so in a HIVE run (one prompt per task) threshold compaction happens **after the final answer**: a summary call that costs money and helps nothing. `false` skips it. A context overflow mid-run also triggers a compaction (read from Pi's source; unverified in a run). |
| `compaction.reserveTokens` | integer, 1024 to 200000 | `16384` | Compaction starts when the context passes the model's window minus this. It also caps the summary's length (0.8 of it), and HIVE's cost estimate for a summary uses it. |
| `compaction.keepRecentTokens` | integer, 1000 to 1000000 | `20000` | How much recent context a compaction keeps verbatim. |
| `steeringMode` | `"all"` or `"one-at-a-time"` | `"one-at-a-time"` | How queued steering messages (from `pi.sendMessage` / `pi.sendUserMessage` with `deliverAs: "steer"`) are delivered: all at once, or one per turn. |
| `followUpMode` | `"all"` or `"one-at-a-time"` | `"one-at-a-time"` | The same for follow-up messages (`deliverAs: "followUp"`). |
| `shellCommandPrefix` | string, at most 4096 characters, no NUL | unset | Prepended to every `bash` tool command, e.g. `"set -o pipefail; export PAGER=cat"`. |
| `shellPath` | `"/bin/bash"` or `"/bin/sh"` | unset (Pi finds bash) | The shell the `bash` tool runs. |
| `images.autoResize` | true or false | `true` | Resize images the `read` tool returns before they reach the model (fewer tokens). |
| `images.blockImages` | true or false | `false` | Replace every image sent to the model with a placeholder. |

Example: `{"compaction": {"enabled": false}, "shellCommandPrefix": "set -o pipefail"}`.

## Files

| Path | What it does in Pi | Constraints |
|---|---|---|
| `SYSTEM.md` | **Replaces** Pi's default system prompt (passed as `--system-prompt`). Pi still adds `APPEND_SYSTEM.md`, the skills list, the date and the working directory after it, but **not** its default tool list and usage guidelines (nor any tool's `promptSnippet` / `promptGuidelines`): the model still receives the tool schemas, but any advice on using them must now come from your prompt. | Optional. Must not be empty: delete the file to get Pi's stock prompt back. |
| `APPEND_SYSTEM.md` | Text **appended** to the system prompt, whichever base prompt is in use (passed as `--append-system-prompt`). The least disruptive way to add guidance, and the place for what other agents keep in `AGENTS.md`. | Optional. |
| `extensions/<name>.ts` or `extensions/<name>.js` | A Pi extension, loaded with `-e`: TypeScript that hooks Pi's agent loop. **How to write one, where it can hook in, what it must never call, and what every event and API method does in a HIVE run are in the extension guide**, which HIVE gives you alongside this document. Pi's own full API declarations, docs and example extensions are in `context/reference/`. | Optional. See "Extensions are checked" below. |
| `extensions/<name>/index.ts` (or `index.js`) plus any other files | An extension **package**, loaded with `-e extensions/<name>`: the index file is the extension, and it can import its other modules with relative imports (`import { x } from "./lib/x.ts"`) and read its data files. The load report names it `extensions/<name>`. | Exactly one of `index.ts` / `index.js`. No `package.json` anywhere in it (Pi would follow its manifest instead, and dependencies can't be installed), and no `extensions/`, `skills/`, `prompts/` or `themes/` directory at its top (Pi would load those on its own, unchecked). Third-party npm packages can't be used; vendor the source you need into the package. |
| `skills/<name>/SKILL.md` | A Pi skill, passed with `--skill`. Pi lists each skill's name and description in the system prompt, and the agent reads the full `SKILL.md` (with the `read` tool) when it decides the skill applies. Other files in the skill directory can be referenced from `SKILL.md`. | Optional. Every directory under `skills/` must contain a `SKILL.md`. `SKILL.md` must start with a YAML frontmatter block (`---` lines) holding a non-empty `description:`; Pi silently skips a skill without one. The skill's name is the frontmatter `name:`, or the directory name when that is absent. Pi lists skills in the prompt only when `read` is in `tools`. |
| `skills/<name>.md` | A single-file skill, passed with `--skill`: the same as a skill directory with only a `SKILL.md`. | Its frontmatter needs both `description:` and `name:` (Pi would otherwise name every file skill `skills`, after its directory). |
| `prompts/<name>.md` | A Pi prompt template, passed with `--prompt-template`. It runs only when the task prompt, after your extensions' `input` handlers, starts with `/<name>`: Pi then replaces the prompt with the template's text, filling `$1`, `$2`, `$@` / `$ARGUMENTS` and `${@:N}` from the words after the name. So a template is useful with an `input` handler that rewrites the task prompt to `/<name> ...`. Messages an extension sends with `pi.sendUserMessage` are never expanded. | Optional. Files directly in `prompts/`. The name may hold only letters, digits, `.`, `_` and `-`. Not empty. Pi's guide: `context/reference/docs/prompt-templates.md`. |
| `settings.json` | See above. | Optional. |
| `team.toml` | The team's structure: roles, edges and limits. See Topology above. | Optional; only together with `agents/`. |
| `agents/<role>.md` | One role's prompt, appended to Pi's stock prompt for that helper. See Topology above. | One per role in `team.toml`; `.md` files only; not empty. |
| `README.md` | Notes for humans. Ignored by Pi. | Optional. |

Skill names must be unique across skill directories and skill files: Pi keeps only the first
skill with a given name.

### Extensions are checked

Each extension must load: one that fails to load, or crashes Pi before the run starts, makes the
trial `harness_load_error`. Extension code that throws during the run makes it `extension_error`:
an event handler that throws (Pi prints `Extension error (...)`), or code that throws outside a
handler (a timer, an unawaited promise) and crashes Pi with a stack trace naming the file. Both
count as 0. Two throws are **not** caught, so test the logic carefully: a registered tool whose
`execute()` throws, and a `tool_call` handler that throws, both become an error tool result the
model sees, and the run goes on. Two extensions that register the same tool name fail to load.

Validation also reads every `.ts` / `.js` file of every extension, packages included: it rejects
a literal tool name missing from `[valves].tools` (above) and any call to `setModel`,
`setThinkingLevel`, `registerProvider` or `unregisterProvider` (see Not editable).

## How a run is judged

A trial counts as completed when Pi's event stream ends normally (`agent_end`) and either the last
model reply finished with `stop` or `length` (the answer is that reply's text), or the run was
ended by tools: every tool result of the last tool batch returned `terminate: true` (the answer is
those tool results' text). A run that crashes, is killed, or ends on a tool call that did not
terminate is `agent_error`, counted as 0.

Child agents count too. A `pi` process an extension starts writes its session into the trial's
trace, and so does an in-process child session (`createAgentSession`); both are checked like the
main run, and a child on another model or reasoning effort makes the trial `model_mismatch`. A
child started with `--no-session` leaves no trace. Candidate extensions may not start agents
(`createAgentSession` and the team tool names are rejected); declare a team instead (Topology
above). In a team run every helper's session is in the trace under `children/<agent id>/`, the
team's logs under `team/`, and a summary in `team_summary.json`; a helper whose session is missing
gets a `.MISSING` marker, and a session HIVE's runtime never started makes the trial
`team_violation`.

## Not editable

- **The model**: provider, id, sampling parameters and the thinking level (reasoning effort).
  They are fixed by the experiment so that a score change reflects the harness, not the model.
  HIVE checks the model on every reply and in every session file, and the gateway refuses any
  request that asks for another model, effort or sampling parameter: such a trial is
  `model_mismatch` and counts as 0. This includes an extension calling `setModel` or
  `setThinkingLevel`, or a `before_provider_request` handler that changes those fields.
- **Run settings**: the Pi version, the time limit per task, offline mode, and the session
  directory. These belong to the experiment.
- **Context files** (`AGENTS.md`, `CLAUDE.md`): Pi would also read them from every directory above
  the task's working directory on the host. Put that text in `APPEND_SYSTEM.md`.
- **Environment variables**: HIVE sets Pi's environment; provider keys are removed on a real run.
- `lineage.json`, which the controller writes.
- Anything outside this directory: the suite, its grader and the controller.

Every one of Pi's own options that is locked, and why (settings.json keys, CLI flags, environment
variables and extension API methods, then how a team's helpers are run):

- `defaultProvider`: P3: the experiment's provider; HIVE writes it
- `defaultModel`: P3: the experiment's model; HIVE writes it, so a child agent that names no model gets it too
- `defaultThinkingLevel`: P3: the experiment's reasoning effort; HIVE writes it
- `enabledModels`: P3: the model scope; HIVE writes it empty
- `thinkingBudgets.minimal`: P3: a thinking budget is reasoning effort; pinned to pi-ai's default 1024
- `thinkingBudgets.low`: P3: a thinking budget is reasoning effort; pinned to pi-ai's default 2048
- `thinkingBudgets.medium`: P3: a thinking budget is reasoning effort; pinned to pi-ai's default 8192
- `thinkingBudgets.high`: P3: a thinking budget is reasoning effort; pinned to pi-ai's default 16384
- `retry.enabled`: P12: every retry is a billed call; pinned to Pi's default (true)
- `retry.maxRetries`: P12: every retry is a billed call; pinned to Pi's default (3)
- `retry.baseDelayMs`: run: retry backoff belongs to the experiment; pinned to Pi's default (2000)
- `retry.provider.timeoutMs`: run: the provider timeout belongs to the experiment; left at the SDK default
- `retry.provider.maxRetries`: P12: SDK retries are billed calls; left at the SDK default
- `retry.provider.maxRetryDelayMs`: run: retry backoff belongs to the experiment; pinned to Pi's default (60000)
- `transport`: isolation: every request must be an HTTP call the model gateway can see; pinned to sse
- `packages`: isolation: npm and git packages need the network and aren't pinned (P13); pinned empty
- `extensions`: isolation: extra resource paths would load files validate never saw; the candidate's own are passed explicitly. Pinned empty
- `skills`: isolation: extra resource paths would load files validate never saw; the candidate's own are passed explicitly. Pinned empty
- `prompts`: isolation: extra resource paths would load files validate never saw; the candidate's own are passed explicitly. Pinned empty
- `themes`: isolation: extra resource paths would load files validate never saw; the candidate's own are passed explicitly. Pinned empty
- `npmCommand`: isolation: package installs run host commands
- `enableInstallTelemetry`: isolation: a network ping; pinned off
- `sessionDir`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--model`: P3: the experiment's model
- `--models`: P3: the model scope
- `--provider`: P3: the experiment's provider
- `--thinking`: P3: the experiment's reasoning effort
- `--api-key`: isolation: credentials; a gateway run's only key is the per-trial token
- `--mode`: run: HIVE reads Pi's JSON event stream
- `--print`: run: one prompt per task, then exit
- `--offline`: run: no startup network calls
- `--session-dir`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--session`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--continue`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--resume`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--fork`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--no-session`: run: each task is one fresh session whose file is the trial's trace (P6)
- `--no-extensions`: isolation: discovery from the user's and the project's Pi config is off; the candidate's own resources are passed explicitly
- `--no-skills`: isolation: discovery from the user's and the project's Pi config is off; the candidate's own resources are passed explicitly
- `--no-prompt-templates`: isolation: discovery from the user's and the project's Pi config is off; the candidate's own resources are passed explicitly
- `--no-themes`: isolation: discovery from the user's and the project's Pi config is off; the candidate's own resources are passed explicitly
- `--no-context-files`: isolation: Pi would read AGENTS.md and CLAUDE.md from every ancestor of the task's working directory on the host; put that text in APPEND_SYSTEM.md instead
- `PI_CODING_AGENT_DIR`: isolation: a fresh agent dir per run, so the user's Pi config never applies
- `PI_CODING_AGENT_SESSION_DIR`: run: child `pi` processes write their sessions into the trace (P6)
- `PI_OFFLINE`: run: no startup network calls
- `PI_SKIP_VERSION_CHECK`: run: no startup network calls
- `PI_CACHE_RETENTION`: P12: long prompt-cache retention changes what a call costs
- `PI_TELEMETRY`: isolation: a network ping
- `PI_PACKAGE_DIR`: isolation: where Pi loads its own package files from
- `pi.setModel`: P3: switches the model
- `pi.setThinkingLevel`: P3: switches the reasoning effort
- `pi.registerProvider`: P3: reroutes or replaces the provider (base URL, models, stream function)
- `pi.unregisterProvider`: P3: removes the provider the experiment runs on
- `helper --no-extensions --no-skills --no-prompt-templates --no-themes --no-context-files`: isolation: every helper gets main's discovery locks; it loads only HIVE's team runtime, and only when its role has out-edges (candidate extensions and skills apply to main only)
- `helper --offline`: run: no startup network calls, for every helper as for main
- `helper --thinking`: P3: every helper runs at the experiment's reasoning effort and never gets --model; it inherits the locked defaultModel, and a helper on another model makes the trial model_mismatch
- `helper --system-prompt ""`: isolation: every helper sits on Pi's stock prompt; its words are agents/<role>.md, passed as the append prompt, so arms differ only in role text
- `helper --no-session`: run: never passed; every helper writes its session under the trace's children/ (P6), and HIVE checks it like main's
- `--mode rpc`: run: peers are concurrent print-mode processes that talk through mailboxes; no agent runs in RPC mode
- `models.json headers`: P12: an x-hive-agent header labels every model call with the agent that made it, so the gateway attributes cost per agent
