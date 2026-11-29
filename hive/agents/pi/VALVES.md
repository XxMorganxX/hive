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
child started with `--no-session` leaves no trace.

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
variables and extension API methods):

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
