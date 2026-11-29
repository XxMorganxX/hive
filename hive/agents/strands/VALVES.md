# Strands candidate: what you may edit

A Strands candidate is a directory. HIVE runs it with Strands Agents (the `strands-agents` Python
SDK, version pinned by the experiment), one fresh entry agent per task, in its own process, with
the task's working directory as the process's working directory. The run gets only what this
directory says: the prompts, the roles, the tools, the context and tool-execution settings, the
extensions and the skills listed below. Strands loads nothing else (no tool directory, no global
config, no AWS defaults).

Every file in the directory is part of the candidate's identity, so anything not listed below is
rejected. Make one isolated change per proposal.

## Topology: roles (agents as tools)

The entry agent can delegate to **roles**: other agents, each with its own system prompt, tools
and context, that it calls as tools. A role is a directory `agents/<role>/`:

| Path | What it does | Constraints |
|---|---|---|
| `agents/<role>/SYSTEM.md` | The role's system prompt. HIVE appends the same working-directory note as for the entry agent. | Required, non-empty. |
| `agents/<role>/agent.toml` | The role's settings (table below). | Optional. Only the keys below. |

The entry agent gets one tool per role, named `<role>`, taking one string `input` (the task it
hands over). The role runs its own loop on that input and its final reply is the tool's result.
Roles are added to the entry agent automatically; don't list them in `tools`. Role names are
1-64 lowercase letters, digits and underscores, starting with a letter, and may not be `main`,
`skills` or a vended tool's name.

| `agent.toml` key | Type | Default | What it does in Strands |
|---|---|---|---|
| `description` | string | Strands' generic "use this agent" text | The tool description the entry agent sees: say when to call this role. |
| `tools` | list of strings | `["shell", "file_editor"]` | The role's own tools: any vended tool, or any tool an extension registers (even one the entry agent's `tools` doesn't list). Not another role: roles are one level deep. An unknown name is `harness_load_error`. |
| `[context]` | table | the entry agent's `[valves.context]` | The role's context management, with the same keys as `[valves.context]`. Given, it replaces the entry agent's table entirely. |
| `preserve_context` | bool | `false` | `false`: every call starts the role from a fresh conversation. `true`: the role keeps its conversation across calls in the run. |
| `delegate` | bool | `false` | `true`: the role's reply becomes the run's final answer and the entry agent stops (Strands tells the model to call it alone in its turn). |

No model key: every role uses the experiment's model (P3). Each role's model calls are labelled
with its name in `trace.jsonl`, and its conversation is saved to `messages/<role>.json`. A role
invoked without an answer is stopped at the experiment's turn limit (`max_turns`), with a
message saying so as its tool result. Extension hooks attach to the entry agent only; a role
gets the extension's tools it lists, not its hooks.

Deeper or other topologies (a role calling roles, Swarm, Graph, the SDK's `subagent` tool) are
built in an extension: see the extension guide. Every agent built anywhere in the run gets the
same guards as a role. A declarative `topology.yaml` is planned.

## Valves in `candidate.toml`

### `[valves]`

| Valve | Type | Default | What it does in Strands |
|---|---|---|---|
| `tools` | list of strings | `["shell", "file_editor"]` | The entry agent's tool allowlist. Vended tools: `shell` (runs one `sh` command in the working directory, fresh shell each call, model-chosen timeout, default 120 s), `file_editor` (view, create, str_replace and insert on files; **absolute paths only**), `python_repl` (runs Python in a fresh process each call) and `notebook` (named text notebooks kept for the run: create, list, read, write, clear). A tool registered by one of your extensions is offered to the model **only if its name is also listed here**; an unlisted one is dropped and is missing from the load report. Tool names must be unique: an extension tool named like a vended tool, a role or another extension's tool makes the trial `harness_load_error`, and a tool registered once the run has started is refused (`extension_error`). A listed name that no vended tool or extension provides makes the trial `harness_load_error`. An empty list (`[]`) gives the agent no tools. |
| `conversation_window` | integer >= 1 | | Deprecated: the old name for `[valves.context]` `window_size` with the sliding window. Use one or the other, not both. |

### `[valves.context]`: how the conversation is kept within the context window

`manager` picks one of Strands' context managers; every other key must belong to that manager.
Without the table, the entry agent uses Strands' default: a sliding window of 40 messages.

| `manager` | Keys (all optional) | What it does in Strands |
|---|---|---|
| `"sliding_window"` (default) | `window_size` (int >= 0, default 40), `should_truncate_results` (bool, default true), `per_turn` (bool or int >= 1, default false), `pin_first` (int >= 0), `proactive_compression` (bool or threshold in (0, 1]) | Drops the oldest messages (keeping tool calls paired with their results) and, on overflow, first truncates large tool results. **By default it trims only when an invocation ends or the context overflows**, so in a single task the window rarely acts: `per_turn = true` trims before every model call (`N`: every Nth), `proactive_compression` trims once the context is that full (`true` = 0.7). `pin_first` protects the first N messages (the task) from eviction. |
| `"summarizing"` | `summary_ratio` (0.1-0.8, default 0.3), `preserve_recent_messages` (int >= 0, default 10), `summarization_system_prompt` (non-empty string), `pin_first`, `proactive_compression` | Replaces the oldest share of the conversation with a summary written by the experiment's model: one extra model call per reduction, counted against the trial's model-call cap. |
| `"null"` | none | Never trims. A conversation that outgrows the context window ends the run (`agent_error`). |
| `"auto"` | none | Strands' context manager: truncates large tool results early (over 1,500 tokens, to a preview the model can retrieve with a `retrieve_context` tool) and summarizes at 85% of the window. |
| `"agentic"` | none | Gives the model `summarize_context`, `truncate_context` and `pin_context` tools and live token usage, so it manages its own context; summarizes on overflow. |
| `"pipeline"` | `strategies` (required: a list of presets, in order), `stash` (bool, default true) | Strands' context manager with your own pipeline of presets: `proactive_summarization` (summarize the oldest at 70%), `large_tool_offloading` (tool results over 2,500 tokens become a 1,000-token preview), `overflow_protection` (drop the oldest when full), `stale_tool_cleanup` (drop tool results older than 5 messages). `stash = true` keeps what was offloaded retrievable (`retrieve_context`). A raw `Offload` strategy needs an extension. |

### `[valves.tool_execution]`: how tool calls run

| Key | Type | Default | What it does in Strands |
|---|---|---|---|
| `executor` | `"concurrent"` or `"sequential"` | `"concurrent"` | How the tool calls of one model turn run: all at once, or one after another in order (no races between edits and shell commands of the same turn). |
| `[valves.tool_execution.background]` | table | absent: off | Background tool execution. With the table, a tool can run in the background while the model keeps working; its result is delivered when it finishes, and a `strands_manage_background_task` tool lets the model check on or wait for tasks. The run always waits for background work before it ends. |
| `background.always` | list of tool names | `[]` | Tools that always run in the background. |
| `background.never` | list of tool names | `[]` | Tools that never do. |
| `background.agentic` | list of tool names | every other tool (`["*"]`) | Tools for which the model chooses (an extra `_background_execution` argument). |
| `background.max_concurrency` | int 1-8 | 4 | Background tasks running at once. |
| `background.timeout_s` | number > 0 | the trial's time limit | Time limit per background task, capped at the trial's time limit. |

These apply to the entry agent. A name the entry agent doesn't have as a tool makes the trial
`harness_load_error`.

No other valve names are accepted. `schema_version` and `agent = "strands"` must stay as they are;
`description` is free text and may be updated to describe the change.

## Files

| Path | What it does in Strands | Constraints |
|---|---|---|
| `SYSTEM.md` | The entry agent's system prompt. Strands has no default prompt of its own, so without this file the model gets only HIVE's one-line note naming the working directory. HIVE always appends that note after your text, because `file_editor` rejects relative paths. | Optional. Must not be empty: delete the file to run without one. |
| `agents/<role>/SYSTEM.md`, `agents/<role>/agent.toml` | A role (see Topology). | As above. |
| `tool_descriptions/<tool>.md` | Replaces the description the model sees for a vended tool (`shell`, `file_editor`, `python_repl`, `notebook`), for every agent that has it. The description is how the model decides when and how to call the tool. | Optional. Only vended tools, and only one some agent uses (the `tools` valve or a role's `tools`). Must not be empty. An extension's tool takes its description from its own code. |
| `extensions/<name>.py` | A Strands extension: hooks on the agent loop, new tools, intervention handlers, and any agents it builds. **Each must define a top-level `def extension()`** with no arguments, returning a `strands.plugins.Plugin` named `<name>`, or a list of Plugins and `InterventionHandler`s named `<name>` or `<name>:<anything>`. How extensions work, where they can hook in, what you must not touch and the pinned API are in the **extension guide** that accompanies this file. | Optional. A file that fails to import, returns the wrong thing, or whose `init_agent` raises makes the trial `harness_load_error`; a hook that raises during the run ends it as `extension_error`. Both count as 0. A tool that raises does not: the model gets an error result and the run goes on. |
| `extensions/<name>/__init__.py` | The same, as a package: `__init__.py` defines `extension()`, and the directory may hold helper modules (imported relatively: `from .rules import check`) and data files (read from `Path(__file__).parent`). It is one extension, reported by its directory. | The package is imported under a private name and never put on `sys.path`. Every `.py` in it is checked like an extension file. A directory without `__init__.py`, or a name used both as a file and a package, is rejected. Only the pinned Strands venv and your own files can be imported: there is no install step. |
| `skills/<name>/SKILL.md` | A Strands skill (`AgentSkills`): its name and description are listed in the system prompt and a `skills` tool lets the agent read the full `SKILL.md` and its other files when it decides the skill applies. The `skills` tool is added automatically whenever there is a skill; do not list it in `tools`. | Optional. Every directory under `skills/` must contain a `SKILL.md` starting with a `---` frontmatter block holding `name:` (equal to the directory name) and a non-empty `description:`. Names are 1-64 lowercase letters, digits and single hyphens. Loose files directly in `skills/` are rejected. |
| `README.md` | Notes for humans. Ignored by Strands. | Optional. |

## How a run is judged

A trial counts as completed only when the entry agent's loop ends normally (`end_turn`) on the
model's final reply; its text is the final answer. A run that hits the step limit (the experiment's
`max_turns` model turns), crashes, is cancelled, or is killed at the time limit is errored and
counts as 0. Throttling that persists after HIVE's short retries, and billing failures
(`insufficient_quota`), are `quota`; other provider failures are `provider_error`. Every model
call of every agent (roles, sub-agents, summaries, judges) counts against the trial's model-call
cap, and the run reports its tokens per agent.

## Not editable

- **The model**: provider, id, parameters, its thinking level (reasoning effort) and its sampling.
  They are fixed by the experiment so that a score change reflects the harness, not the model.
  HIVE records the model the provider reports on every response and checks every agent's model
  object before and after every call: a run that answers with another model, replaces any agent's
  `model` or `aux_model`, changes the model's config, or builds an agent on any other model (a
  model id string would make Strands build a Bedrock model, which HIVE disables) is marked
  `model_mismatch` and counted as 0.
- **Run settings**: the Strands version, the time limit, the step limit (`max_turns`, which also
  caps every other agent), the retry policy, the environment and the price table. These belong to
  the experiment.
- `lineage.json`, which the controller writes.
- Anything outside this directory: the suite, its grader and the controller.

### Locked Strands options

Every other option of Strands at the pinned version is a valve above or reachable from an
extension. These are not, and why:

- `Agent.model`: P3: every agent uses the experiment's model object; another model object or a model id is model_mismatch
- `Agent.load_tools_from_directory`: isolation: it would import and hot-reload code from the task's working directory
- `Agent.aux_model`: P3: side calls (summaries, judges, steering) use the experiment's model; any other aux_model is model_mismatch
- `Agent.session_manager`: isolation: it persists the conversation outside the trial (P7)
- `Agent.memory_manager`: isolation: memories outlive the trial, and extraction makes model calls of its own (P12)
- `Agent.retry_strategy`: P12: every retry is a billed call; HIVE's retry (the experiment's max_model_attempts) is the only one, or None for none
- `Agent.sandbox`: isolation: commands run in HIVE's host sandbox, which records every shell so a timeout can stop it
- `Agent.storage`: isolation: it persists agent state outside the trial
- `Agent.__call__.prompt`: run: the task's instruction is the suite's
- `Agent.__call__.limits`: run: the entry agent's turn limit is the experiment's max_turns (every other agent is capped at it too)
- `BackgroundTasksConfig.wait_for_completion`: run: a run must not end while its tools still run
- `vended_tools.a2a_client`: isolation: it talks to remote agents, whose models are outside the gateway (P3); validate rejects importing it
- `vended_tools.http_request`: isolation: network access is the experiment's policy, not the harness's; validate rejects importing it
- `vended_tools.mcp_router`: isolation: it starts tool servers outside the trial's process; validate rejects importing it or strands.tools.mcp
- `vended_tools.web_fetch`: isolation: it fetches from the network, and validate rejects importing it (its 'web-fetch' extra is not installed anyway)
