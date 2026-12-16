HIVE's preface to Pi 0.75.3's extension API. Pi's own declarations, docs and example
extensions, verbatim at the pinned version, are in `context/reference/` (read-only):

- `types/pi-coding-agent/dist/core/extensions/types.d.ts`: `ExtensionAPI`, every event and its
  result type, `ExtensionContext`, `ToolDefinition`. The files it imports sit next to it, in
  each package's own layout; `types/pi-coding-agent/dist/index.d.ts` lists everything an
  extension can import from `@earendil-works/pi-coding-agent` (built-in tool factories such as
  `createBashToolDefinition`, truncation helpers, `createAgentSession`, ...).
- `docs/extensions.md` (the full guide), `docs/settings.md`, `docs/compaction.md`,
  `docs/skills.md`, `docs/prompt-templates.md`.
- `examples/extensions/`: e.g. `structured-output.ts` (a tool that ends the run),
  `subagent/` (child agents), `custom-compaction.ts`, `tool-override.ts`, `input-transform.ts`.

Pi's docs describe interactive Pi. HIVE runs it headless (`pi --mode json -p`, one prompt per
task, `ctx.hasUI === false`), and the tables below say what each event and method does there.
"Observed" means checked by running Pi 0.75.3; "from source" means read in Pi's code but not
run; "unverified" marks what neither settled.

### Minimal extension

```ts
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

export default function (pi: ExtensionAPI) {
    pi.on("tool_call", async (event, ctx) => {
        if (event.toolName === "bash" && String(event.input.command).includes("rm -rf")) {
            return { block: true, reason: "destructive command blocked" };
        }
    });
    pi.registerTool({
        name: "submit", // HIVE: must also be listed in [valves].tools
        label: "Submit",
        description: "Submit the final answer and end the run.",
        parameters: Type.Object({ answer: Type.String() }),
        async execute(toolCallId, params) {
            // terminate: true ends the run after this tool batch; HIVE takes this text as the answer.
            return { content: [{ type: "text", text: params.answer }], details: {}, terminate: true };
        },
    });
}
```

Imports that resolve: Node built-ins, `@earendil-works/pi-coding-agent`, `@earendil-works/pi-agent-core`,
`@earendil-works/pi-ai`, `@earendil-works/pi-tui`, `typebox` (also `typebox/compile`, `typebox/value`),
and relative imports of your own package's files (observed). Nothing else: there is no install step.

### Events: `pi.on(event, handler)`

Handlers run in load order (`-e` order: extension files and packages sorted by path). A handler
that throws is reported as an extension error and the run goes on, except in `tool_call`.

| Event | Fires in a HIVE run | A handler can |
|---|---|---|
| `pi.on("resources_discover")` | Yes, once at startup, after `session_start` (from source) | Return `{skillPaths, promptPaths}` to add skills and templates; the system prompt is rebuilt. Point only at files inside your candidate. |
| `pi.on("session_start")` | Yes, once at startup (`reason: "startup"`) | Observe; set up state. |
| `pi.on("session_shutdown")` | Yes, after the final answer, while Pi shuts down (from source) | Observe; code here still runs before grading and counts toward the time limit. |
| `pi.on("input")` | Yes, for the task prompt (`source: "interactive"`) and for each `pi.sendUserMessage` (`source: "extension"`) | Return `{action: "transform", text}` to rewrite it (chained), or `{action: "handled"}`, which skips the model: the run then ends with no answer (`agent_error`). Runs before skill (`/skill:x`) and template (`/name`) expansion. |
| `pi.on("before_agent_start")` | Once per prompt: the task prompt, plus any `sendUserMessage` sent while the agent is idle | Return `{systemPrompt}` (chained) to replace the system prompt, or `{message}` to add a custom message the model sees as a user message. |
| `pi.on("agent_start")` | Yes | Observe. |
| `pi.on("turn_start")` | Yes, before each model call of the run | Observe; a good place for `pi.setActiveTools`. |
| `pi.on("context")` | Before every model call | Return `{messages}` to replace what this one call sends. `event.messages` is a deep copy and the edit is not saved, so re-apply it on every call. The main lever for shrinking context mid-run. |
| `pi.on("before_provider_request")` | Before every HTTP request to the model | Return a replacement payload (e.g. `tool_choice`, `parallel_tool_calls`, `truncation`, `max_output_tokens`, cache keys). The gateway refuses another model, effort or sampling parameter (`temperature`, `top_p`, `seed`, `verbosity`, ...): the trial becomes `model_mismatch`. |
| `pi.on("after_provider_response")` | After each HTTP response's headers | Observe `status` and `headers`. |
| `pi.on("message_start")` | Yes, for every message | Observe. |
| `pi.on("message_update")` | Yes, for each streamed delta of an assistant message | Observe (e.g. to watch for something mid-stream). |
| `pi.on("message_end")` | Yes, for user, assistant, tool-result and custom messages; check `event.message.role` | Return `{message}` (same role) to replace it in place, before its tool calls run, so it can repair tool calls (from source). The replacement is what Pi prints and saves and what HIVE judges: keep `stopReason`, `usage`, `provider` and `model`. |
| `pi.on("tool_call")` | Before each tool runs | Return `{block: true, reason}`, or mutate `event.input` in place (not re-validated). A throw here becomes an error tool result the model sees and is **not** reported as an extension error. |
| `pi.on("tool_execution_start")` | Yes | Observe. |
| `pi.on("tool_execution_update")` | When a tool streams partial output | Observe. |
| `pi.on("tool_execution_end")` | Yes | Observe; `event.result` is the tool's full result, `terminate` included. |
| `pi.on("tool_result")` | After each tool | Return `{content, details, isError}` to replace the result (chained). |
| `pi.on("turn_end")` | After each model call and its tools | Observe; a good place for `pi.sendUserMessage(text, {deliverAs: "followUp"})` to keep the run going. |
| `pi.on("agent_end")` | Yes, once, after the last message | Observe. A `sendUserMessage` from here starts a prompt print mode doesn't wait for (from source); use `turn_end`. |
| `pi.on("session_before_compact")` | Whenever a compaction starts (below) | Return `{cancel: true}`, or `{compaction: {summary, firstKeptEntryId, tokensBefore}}` to supply the summary yourself (no model call, no cost). |
| `pi.on("session_compact")` | After a compaction | Observe the saved entry. |
| `pi.on("session_before_switch")` | Never: only command actions trigger it | Nothing in a HIVE run. |
| `pi.on("session_before_fork")` | Never: only command actions trigger it | Nothing in a HIVE run. |
| `pi.on("session_before_tree")` | Never: only command actions trigger it | Nothing in a HIVE run. |
| `pi.on("session_tree")` | Never: only command actions trigger it | Nothing in a HIVE run. |
| `pi.on("model_select")` | Only if the model changes, which is forbidden | Nothing in a HIVE run. |
| `pi.on("thinking_level_select")` | Only if the thinking level changes, which is forbidden; whether it fires for the starting level is unverified | Nothing in a HIVE run. |
| `pi.on("user_bash")` | Never: only an interactive `!command` | Nothing in a HIVE run. |

**Compaction in a HIVE run** (from source). Pi checks its threshold (`compaction.*` in
`settings.json`) only when a run ends, so threshold compaction happens after the final answer
and only costs money; `compaction.enabled: false` in `settings.json` skips it. A context-overflow
error mid-run starts a compaction and a retry that print mode doesn't wait for, so that run most
likely ends with the provider error (unverified). `ctx.compact()` aborts the run in progress
before it compacts: called mid-run, the run ends `aborted` (reported as `provider_error`). So
shrink the context with `context` instead.

### Methods: `pi.*`

| Method | In a HIVE run | Notes |
|---|---|---|
| `pi.on` | Works | See above. |
| `pi.registerTool` | Works, at load or later | The name must be in `[valves].tools` (validation checks literal names). The same name as a built-in replaces it; two extensions registering one name fail to load. Fields beyond the minimum: `promptSnippet` / `promptGuidelines` (lines in Pi's default prompt; dropped when `SYSTEM.md` replaces it), `prepareArguments` (repair raw arguments before validation), `executionMode` (`"sequential"` or `"parallel"`, the default). A result with `terminate: true` ends the run once every result of the batch says so (observed); HIVE counts it completed with those results' text as the answer. |
| `pi.sendMessage` | Works | Add a custom message (the model sees it as a user message): `deliverAs: "steer"` (before the next model call), `"followUp"` (after the agent would stop) or `"nextTurn"`; `triggerTurn` starts a turn when idle. Queues drain per `steeringMode` / `followUpMode` in `settings.json`. |
| `pi.sendUserMessage` | Works while the run is going | A user message, through `input` handlers but never template expansion. While streaming, pass `deliverAs`; from `agent_end` it starts a prompt print mode doesn't await. |
| `pi.appendEntry` | Works | Save a custom entry in the session file (not sent to the model): evidence the overseer can read in the trace. |
| `pi.exec` | Works | Run a command (`cwd`, `timeout`, `signal` options). HIVE kills what a run leaves behind. |
| `pi.getActiveTools` | Works | |
| `pi.getAllTools` | Works | Every tool with its schema and source. |
| `pi.setActiveTools` | Works | Switch tools per phase; it can only pick from `[valves].tools`, and the system prompt is rebuilt. |
| `pi.getThinkingLevel` | Works | Read only. |
| `pi.getCommands` | Works | Lists commands, templates and `skill:<name>` entries. |
| `pi.events` | Works | An event bus shared by your extensions (`emit` / `on`). |
| `pi.registerFlag` | Works | HIVE passes no flag values, so `pi.getFlag` returns the default you register. |
| `pi.getFlag` | Works | Returns the registered default. |
| `pi.setModel` | **Forbidden** (P3) | Validation rejects the call; a reply from another model is `model_mismatch`. |
| `pi.setThinkingLevel` | **Forbidden** (P3) | Validation rejects the call; a level change is `model_mismatch`. |
| `pi.registerProvider` | **Forbidden** (P3) | It can reroute or replace the model, even past the gateway. |
| `pi.unregisterProvider` | **Forbidden** (P3) | |
| `pi.registerCommand` | Registers; never runs | Commands run only for a prompt that starts with `/` before `input` handlers; the task prompt is the suite's. |
| `pi.registerShortcut` | No effect | TUI only. |
| `pi.registerMessageRenderer` | No effect | TUI only. |
| `pi.setSessionName` | Works; no effect | Session-picker metadata. |
| `pi.getSessionName` | Works | |
| `pi.setLabel` | Works; no effect | `/tree` bookmarks. |

### `ctx` (the handler's second argument, `ExtensionContext`)

`ctx.cwd` is the task's working directory. `ctx.sessionManager` reads the session (don't write
to it). `ctx.model` and `ctx.modelRegistry` reach the experiment's model and its key, so an
extension can make side calls: on a real run they go through the gateway and are billed to the
trial. **Extensions may not build agents.** Validation rejects a candidate extension that calls
`createAgentSession` or registers `delegate`, `send_message` or `read_messages` (HIVE's team
tools). To run more than one agent, declare a team in `team.toml` and `agents/<role>.md` (see
"Topology: who does the work" in the valves document); HIVE's own runtime starts the helpers,
enforces the team's limits and keeps every helper's trace. A child `pi` process started from
an extension or `bash` can't be caught before the run: in a team run, a session file HIVE's
runtime never registered makes the trial `team_violation` (scored 0). `ctx.getContextUsage()` gives tokens
and the window; `ctx.getSystemPrompt()` the current prompt; `ctx.isIdle()`, `ctx.signal` and
`ctx.hasPendingMessages()` work. `ctx.abort()` ends the run `aborted` (reported as
`provider_error`). `ctx.shutdown()` does nothing in print mode (from source). `ctx.compact()`
aborts the run first (above). `ctx.ui` is a no-op and `ctx.hasUI` is false.

### Beyond the documented API

An extension shares Pi's own module instances (a probe during HIVE's research found an
imported `AgentSession` to be the running Pi's class; not re-checked since), so it can patch Pi's internals too. HIVE's checks on the model, the
thinking level and the load report then still hold where they read Pi's output and the
gateway's ledger, and nowhere else; anything that hides the model from them breaks the
experiment (P3) and is out of bounds like the forbidden methods.
