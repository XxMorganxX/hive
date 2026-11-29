# Deep Agents candidate: what you may edit

A Deep Agents candidate is a directory. HIVE runs it with LangChain Deep Agents (deepagents
0.7.28, pinned), one fresh agent per task, in a subprocess of its own whose working directory is
the task's working directory. The agent gets real file and shell tools rooted there: `/` in the
file tools is the working directory, and HIVE adds a short note with its absolute path to the
system prompt. Nothing is read from the user's or the machine's configuration: the only prompts,
extensions, skills, subagents and memory the agent gets are the ones in this directory.

Every file in the directory is part of the candidate's identity, so anything not listed below is
rejected. Make one isolated change per proposal. Everything below is optional: a candidate that
sets nothing runs stock Deep Agents with the eight file and shell tools.

The rule behind this list: anything that shapes how the harness uses the model is editable. What
is locked names the principle that locks it (see "Not editable").

## Topology: who does the work

The main agent can delegate a subtask to a subagent with the `task` tool. Each subagent is a fresh
agent with its own prompt, tools and middleware, the same model, and its own context; its final
reply comes back as the `task` result. Subagents can't delegate further (depth 1). Several `task`
calls in one reply run in parallel. Every subagent's model calls count toward the trial's one
model-call limit, its steps toward the step limit, and HIVE's tool allowlist and tool-error
handling apply to it. List `task` in the `tools` valve whenever there is a subagent, and only then.

| Where | What it does |
|---|---|
| `subagents/<name>.md` | One custom subagent. The file is a `---` frontmatter block, then the subagent's system prompt (non-empty). Frontmatter keys, one line each, lists written `[a, b]`: `name` (required, equal to the file name, lowercase letters, digits and single hyphens; not `general-purpose` or `main`); `description` (required: the line the main agent sees in the `task` tool, so it decides when to delegate); `tools` (a subset of the `tools` valve without `task`; default: the valve without `task`); `skills` (names under `skills/`; the subagent sees only these; default none); `middleware` (extension names, in order; default none); `mode` (`isolated`, the default: starts from the task description alone; or `fork`: continues the main agent's conversation and prompt with this file's body appended, can't set `skills`, and also runs the main agent's middleware, its own entries replacing same-named ones); `response_schema` (a file name in `subagents/`, see below). `model`, `interrupt_on`, `permissions` and `system_prompt` are rejected. |
| `subagents/<name>.schema.json` | A JSON schema (`"type": "object"`) a subagent's final answer must follow, named by its `response_schema`. The main agent receives the answer as JSON. Each schema file must be used by a subagent. |
| `general_purpose_subagent` valve | true / false (default false). Adds deepagents' stock general-purpose subagent: the main agent's tools without `task`, every skill, and by default the main agent's extensions (fresh instances). |
| `general_purpose_description` valve | string. Replaces the general-purpose subagent's line in the `task` tool. Needs `general_purpose_subagent = true`. |
| `general_purpose_middleware` valve | list of extension names, in order (default: the `[valves.main] middleware` list). Needs `general_purpose_subagent = true`. |
| `prompts/general_purpose.md` | The general-purpose subagent's system prompt (default: deepagents' stock one). |
| `tool_descriptions/task.md` | The `task` tool's description. Must contain `{available_agents}`, where deepagents lists the subagents with their descriptions; no other `{...}` (write a literal brace as `{{` or `}}`). |
| `[valves.main]` `middleware` | list of extension names, in order (first = outermost): the extensions the main agent runs. Default: every extension, in file-name order. |

## Valves in `candidate.toml`

Top-level keys of `[valves]`, then its tables. Unknown keys, wrong types and out-of-range values
are rejected. A context size is a `[kind, value]` pair: `["tokens", 50000]`, `["messages", 40]`, or
`["fraction", 0.5]` of the model's context window (in (0, 1]).

| Valve | Type | Default | What it does |
|---|---|---|---|
| `tools` | list of strings | `["ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute"]` | The tool allowlist over built-in and extension tools alike, for the main agent (and the default for subagents). A tool not listed is hidden from the model, and a call to it is refused. Built-ins: the eight defaults (`execute` runs a shell command in the working directory), `task` (with a subagent), `write_todos` (with `[valves.planning] todo_list`), `compact_conversation` (with `[valves.summarization] compact_tool`). A tool an extension registers must be listed here, or that extension fails to load. Names must be unique. |
| `general_purpose_*` | | | See Topology above. |
| `[valves.main]` `middleware` | list | every extension | See Topology above. |
| `[valves.filesystem]` `tool_token_limit_before_evict` | positive integer or `false` | 20000 | A tool result longer than about 4 × this many characters (shell output included; file reads are not evicted) is saved to a file and replaced by a preview and its path, which the agent can `read_file`. `false`: never evict. |
| `[valves.filesystem]` `human_message_token_limit_before_evict` | positive integer or `false` | 50000 | The same for a very long user message (the task). |
| `[valves.filesystem]` `grep_max_count` | positive integer | 1000 | Default cap on `grep` matches. |
| `[valves.filesystem]` `max_output_bytes` | positive integer | 100000 | Cap on one `execute` command's output. |
| `[valves.summarization]` `enabled` | true / false | true | deepagents' summarizer: when the conversation reaches `trigger`, older messages are summarized by the same model (one more model call) and saved to a history file the agent can read; `keep` recent messages stay verbatim. `false` removes it from every agent. |
| `[valves.summarization]` `trigger` | context size, or a list of them (any one triggers) | deepagents' choice from the model: 85% of the context window | When to summarize. |
| `[valves.summarization]` `keep` | context size | deepagents' choice: 10% of the context window | What stays verbatim. |
| `[valves.summarization]` `trim_tokens_to_summarize` | positive integer or `false` | `false` (summarize everything older than `keep`) | Token budget of older history sent to the summarizer. |
| `[valves.summarization.truncate_args]` | table: `trigger` (context size or `false`), `keep` (context size), `max_length` (characters), `truncation_text` | deepagents' choice: trigger and keep as above, 2000, `...(argument truncated)` | A cheaper step before summarizing: long tool-call arguments (file contents written, patches) in older messages are clipped. |
| `[valves.summarization]` `compact_tool` | true / false | false | Adds the `compact_conversation` tool, so the model can summarize on its own (list it in `tools`). Needs `enabled`. |
| `[valves.planning]` `todo_list` | true / false | false | Adds LangChain's `TodoListMiddleware`: a `write_todos` planning tool and a prompt section on using it, in every agent whose tools list `write_todos` (list it in `tools`). |
| `[valves.skills]` `pinned` | list of skill names | `[]` | Skills whose `SKILL.md` is put in the main agent's conversation before its first model call, instead of waiting for the model to read it. |
| `[valves.skills]` `gated_tools` | list of extension tool names | `[]` | Progressive disclosure: these tools stay hidden until the model reads a skill whose frontmatter lists them under `metadata:` `include_tools: <names>` (space-separated). Each must be an extension tool listed in `tools`. |
| `[valves.rubric]` `max_iterations` | integer 1 to 5 | 3 | Grading passes per run when `rubric/RUBRIC.md` exists. |

`schema_version` and `agent = "deepagents"` must stay as they are; `description` is free text and
may be updated to describe the change.

## Files

| Path | What it does | Constraints |
|---|---|---|
| `SYSTEM.md` | The main agent's system prompt (`create_deep_agent(system_prompt=...)`). HIVE appends its working-directory note; deepagents adds its own sections after that (planning, skills, memory, and with skills a note on shell vs. virtual paths). | Must not be empty: delete it to have no prompt of your own. |
| `PROMPT_SUFFIX.md` | Appended last to the system prompt of **every** agent: main, general-purpose and custom subagents. | Not empty. |
| `memory/AGENTS.md` | Notes deepagents injects into the main agent's system prompt (forks get it too). The agent works on a per-trial copy: nothing it writes there survives the trial. | `memory/` holds only `AGENTS.md`; not empty. |
| `extensions/<name>.py`, `extensions/<name>/__init__.py` | Python code that hooks the agent loop: LangChain `AgentMiddleware` and tools. Each extension defines `def extension():` (sync, no arguments) returning a list of middleware, tools and/or plain functions with docstrings (made into tools); see the extension guide. A package (`extensions/<name>/`) may hold helper modules (imported relatively, `from .rules import X`) and data files (read with `Path(__file__).parent`). | `<name>` is a Python identifier. Data files only inside a package; no compiled modules. `validate` parses every `.py` (it never runs one) and rejects a missing or async `extension` and any use of APIs that build or switch the model, or build agents or hosted tools. |
| `skills/<name>/SKILL.md` | A deepagents skill. Its name and description are listed in the system prompt, and the agent reads the full `SKILL.md` (with `read_file`, under `/skills/`) when it decides the skill applies. Other files in the skill directory can be referenced from `SKILL.md`. The main and general-purpose agents see every skill; a custom subagent only those it names. | Every directory under `skills/` needs a `SKILL.md` starting with a `---` frontmatter block holding `name:` (equal to the directory name: lowercase letters, digits and single hyphens) and a non-empty `description:`. The agent works on a copy. |
| `subagents/<name>.md`, `subagents/<name>.schema.json` | See Topology. | |
| `tool_descriptions/<tool>.md` | Replaces the description the model sees for that tool, in every agent: a built-in, `task`, `write_todos`, `compact_conversation` or an extension tool. Descriptions steer when and how the model uses a tool. | `<tool>` must be in the `tools` valve. `task.md` must contain `{available_agents}`. Not empty. |
| `prompts/filesystem.md` | A section about the file and shell tools, appended to every agent's system prompt (stock: none). | Not empty. |
| `prompts/skills.md` | The skills section of the system prompt, a template: must contain `{skills_locations}`, `{skills_load_warnings}` and `{skills_list}` (stock: deepagents' "Skills System" text). | No other `{...}`; write a literal brace as `{{` or `}}`. |
| `prompts/memory.md` | The memory section, a template: must contain `{agent_memory}` (stock: deepagents' text, which tells the agent to save learnings with `edit_file`). | As above. |
| `prompts/summary.md` | The summarizer's prompt, a template: must contain `{messages}` (stock: deepagents' context-extraction prompt). | As above. |
| `prompts/planning.md` | The planning section that comes with `write_todos` (stock: LangChain's). | Not empty. |
| `prompts/general_purpose.md` | See Topology. | Not empty. |
| `rubric/RUBRIC.md` | Turns on deepagents' grade-and-revise loop (`RubricMiddleware`): whenever the main agent would finish, a grader (the same model, no tools) checks its transcript against this rubric; if it finds gaps, they come back as a new user message and the agent continues, up to `[valves.rubric] max_iterations` passes. Each pass is at least one more model call. | Not empty. |
| `rubric/GRADER.md` | The grader's instructions (stock: deepagents' grader prompt). | Needs `rubric/RUBRIC.md`. |
| `README.md` | Notes for humans. Ignored by the agent. | |

## Extensions

Extensions are first-class: the controller renders an extension guide for you (where each hook
sits, what it can change, its caveats, what is forbidden, and the pinned API reference), and the
framework's own source is in `context/reference/`. In short, each extension defines
`def extension():` returning `AgentMiddleware` instances, `BaseTool` objects and/or plain
functions. The runner calls it once for every agent that names it, so each agent gets fresh
objects. The controller checks every run: an extension that fails to import, lacks `extension()`,
returns anything else (a dict, provider-hosted tool included), has an async-only hook, registers a
tool missing from `tools`, or returns middleware named like an entry of deepagents' middleware
stack, a HIVE guard or a middleware HIVE builds from the valves (only `SummarizationMiddleware` may
be taken, by one extension per agent, and not with summarization switched off) makes the trial
`harness_load_error`; an exception thrown by extension code during the run makes it
`extension_error`. Both score 0. An exception thrown by a tool itself does **not**: it becomes an
error result the model sees, and the run goes on.

## How a run is judged

A trial counts as completed only when the main agent's run finishes normally and its last message
is a model reply with no tool calls. Hitting the model-call limit or the step (recursion) limit, a
crash, or a run that ends any other way is `agent_error`; a provider rate limit or billing failure
is `quota`; any other provider failure is `provider_error`. All score 0. The trace labels every
model call with the agent that made it (`main`, `general-purpose`, a subagent's name,
`rubric_grader`), and evicted tool results and summarized history are kept with it, not in the
working directory.

## Not editable

- **The model**: provider, id and its thinking level (reasoning effort) are fixed by the experiment
  so that a score change reflects the harness, not the model. Every agent, the summarizer and the
  rubric grader use the one model instance. Sampling parameters are refused at the model gateway.
  HIVE checks every request made through the agent's model and every reply it traces: a run that
  sends a request with another model or reasoning effort, or gets a reply from another model, is
  marked `model_mismatch` and counted as 0. Extension code runs in the same process as the agent,
  so these checks catch mistakes and plain violations; they are not a sandbox. Getting around them,
  for example by calling the provider client behind the model directly, is forbidden.
- **Run settings**: the deepagents version, the time limit per task (which also caps how long one
  shell command may ask to run), the model-call and step limits, the default shell command timeout
  and the provider retry policy. These belong to the experiment.
- `lineage.json`, which the controller writes.
- Anything outside this directory: the suite, its grader and the controller.

Every native Deep Agents option HIVE locks, and why (P3: the model; P12: spend; isolation:
secrets, host, network and trial independence; run: the experiment's run settings). Options not
listed here or above are either exposed through the files and valves above or have no effect on a
headless run.

- `create_deep_agent.model`: P3: the experiment's one model instance is passed everywhere; a candidate never names a model
- `create_deep_agent.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `create_deep_agent.interrupt_on`: run: trials are headless; a human-in-the-loop pause would end the trial unfinished
- `create_deep_agent.response_format`: run: the suite owns the final answer's shape; a structured run ends on a tool message the completion check rejects
- `create_deep_agent.checkpointer`: isolation: state kept between invocations would leak across trials (trial independence)
- `create_deep_agent.store`: isolation: state kept between invocations would leak across trials (trial independence)
- `create_deep_agent.name`: run: the main agent is 'main' in the trace, so every model call can be attributed
- `create_deep_agent.cache`: isolation: state kept between invocations would leak across trials (trial independence)
- `FilesystemMiddleware.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `FilesystemMiddleware.max_execute_timeout`: run: bound to the trial's time limit
- `SubAgentMiddleware.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `SummarizationMiddleware.model`: P3: the experiment's one model instance is passed everywhere; a candidate never names a model
- `SummarizationMiddleware.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `SummarizationMiddleware.summarizer`: P3: the experiment's one model instance is passed everywhere; a candidate never names a model
- `SkillsMiddleware.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `MemoryMiddleware.backend`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `RubricMiddleware.model`: P3: the experiment's one model instance is passed everywhere; a candidate never names a model
- `RubricMiddleware.grader_middleware`: run: HIVE's guards (tool allowlist, tool errors, step limit)
- `LocalShellBackend.root_dir`: isolation: the trial's workdir, which the grader reads
- `LocalShellBackend.virtual_mode`: isolation: keeps file tools inside the workdir
- `LocalShellBackend.timeout`: run: the experiment's shell_timeout_s
- `LocalShellBackend.env`: isolation: PATH, HOME, LANG and the trial marker only; never a credential
- `LocalShellBackend.inherit_env`: isolation: see LocalShellBackend.env
- `CompositeBackend.default`: isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment
- `CompositeBackend.routes`: isolation: per-trial copies of skills and memory, and the artifacts route
- `CompositeBackend.artifacts_root`: isolation: evicted results and history go to the trace, not the graded workdir
- `SubAgent.model`: P3: the experiment's one model instance is passed everywhere; a candidate never names a model
- `SubAgent.interrupt_on`: run: trials are headless; a human-in-the-loop pause would end the trial unfinished
- `CompiledSubAgent.name`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `CompiledSubAgent.description`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `CompiledSubAgent.runnable`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `CompiledSubAgent.mode`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.name`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.description`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.graph_id`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.url`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.headers`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
- `AsyncSubAgent.mode`: isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway
