Pinned to **strands-agents 1.61.1** (with openai 2.54.0), Python 3.12. Every signature below was excerpted
from the installed package. This page is the short version: the SDK's own source for everything an
extension can use is in `context/reference/strands/` (start with `agent/agent.py`, `hooks/events.py`,
`plugins/plugin.py`, `interventions/handler.py`, `multiagent/` and `vended_plugins/`). What HIVE adds
or locks on top of the SDK is said here.

### A complete extension (`extensions/guard.py`)

```python
from strands import tool
from strands.hooks import AfterToolCallEvent, BeforeToolCallEvent
from strands.plugins import Plugin, hook


class Guard(Plugin):
    name = "guard"  # must equal the file's stem

    def init_agent(self, agent) -> None:  # optional; runs first, once, when the agent is built
        agent.state.set("blocked", 0)

    @hook  # registered for the event type in the annotation
    def block_rm(self, event: BeforeToolCallEvent) -> None:
        command = str(event.tool_use["input"].get("command", ""))
        if event.tool_use["name"] == "shell" and "rm -rf" in command:
            event.cancel_tool = "rm -rf is blocked; delete files one by one"
            event.agent.state.set("blocked", event.agent.state.get("blocked") + 1)

    @hook
    def shorten(self, event: AfterToolCallEvent) -> None:
        content = event.result.get("content", [])
        if content and "text" in content[0] and len(content[0]["text"]) > 20000:
            event.result = {**event.result, "content": [{"text": content[0]["text"][:20000] + "\n[truncated]"}]}

    @tool  # offered to the model only if "word_count" is listed in the tools valve
    def word_count(self, text: str) -> int:
        """Count the words in text. (The docstring is the tool description the model sees.)"""
        return len(text.split())


def extension():
    return Guard()
```

### `strands.plugins`

```python
class Plugin(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...            # a class attribute `name = "..."` satisfies it
    def __init__(self) -> None: ...       # discovers @hook and @tool methods; call super().__init__() if you override
    @property
    def hooks(self) -> list[HookCallback]: ...
    @property
    def tools(self) -> list[DecoratedFunctionTool]: ...
    def init_agent(self, agent: "Agent") -> None | Awaitable[None]: ...   # sync or async

def hook(func: HookCallback | None = None)   # @hook or @hook(); event type(s) inferred from the annotation;
                                             # a union (A | B) registers for each member
```

Attachment order per plugin (`plugins/registry.py` `add_and_init`): duplicate-name check, `init_agent(agent)`,
then the `@hook` methods, then the `@tool` methods. A duplicate plugin name raises `ValueError`. Strands itself
lets a `@tool` silently replace a same-named tool; HIVE does not: a tool name already taken by a vended tool or
another extension is `harness_load_error`. `agent.tool_registry.register_tool(...)` or `.replace(...)` once the
run has started is refused (`ToolRefused`) and ends the run as `extension_error`.

### `strands.tool`

```python
def tool(func=None, description: str | None = None, inputSchema: dict | None = None,
         name: str | None = None, context: bool | str = False)
```

The schema comes from the type hints, the description from the docstring (Args: sections describe
parameters). `context=True` injects `tool_context: ToolContext` (fields: `tool_use`, `agent`,
`invocation_state`, `cancel_signal`). A tool may be sync or async. A raised exception becomes a
`{"status": "error"}` result for the model; the run continues.

### Hooks without a Plugin decorator

```python
# strands.agent.agent.Agent
def add_hook(self, callback: HookCallback[TEvent],
             event_type: type[TEvent] | list[type[TEvent]] | None = None, *, order: float = 0) -> None

# strands.hooks.HookRegistry (agent.hooks)
def add_callback(self, event_type: type[TEvent] | list[type[TEvent]] | None,
                 callback: HookCallback[TEvent], *, order: float = 0) -> None
def add_hook(self, hook: HookProvider) -> None

class HookProvider(Protocol):
    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None: ...

class HookOrder:  # lower runs first; equal orders keep registration order
    SDK_FIRST = -100; INTERVENTION_OUTPUT = -90; DEFAULT = 0; MODEL_ROUTING = 50; INTERVENTION_INPUT = 90; SDK_LAST = 100
```

Callbacks take one event argument and may be `async def`, except for `AgentInitializedEvent`. "After"
events (AfterModelCall, AfterToolCall, AfterTools, AfterInvocation) run callbacks in **reverse** order.
Any exception a callback raises propagates and **ends the run** (`EventLoopException`; HIVE: `extension_error`).

### Events (`from strands.hooks import ...`)

Every event has `agent` (the running `Agent`). Assigning any field not listed as writable raises
`AttributeError("Property <name> is not writable")`, which ends the run.

| Event | Read | Writable |
|---|---|---|
| `BeforeInvocationEvent` | `invocation_state: dict`, `messages: list[Message] \| None` | `messages`, `cancel: bool \| str` |
| `AfterInvocationEvent` | `invocation_state`, `result: AgentResult \| None` | `resume: str \| list[ContentBlock] \| list[Message] \| None` |
| `BeforeModelCallEvent` | `invocation_state`, `projected_input_tokens: int \| None` | `cancel: bool \| str` |
| `AfterModelCallEvent` | `invocation_state`, `stop_response: ModelStopResponse \| None` (`.message`, `.stop_reason`), `exception: Exception \| None` | `retry: bool` |
| `BeforeToolsEvent` | `message: Message` (the assistant turn holding the tool calls), `invocation_state` | `cancel: bool \| str` |
| `AfterToolsEvent` | `message`, `invocation_state` | `end_turn: bool \| str \| list[ContentBlock]` |
| `BeforeToolCallEvent` | `tool_use: ToolUse`, `selected_tool: AgentTool \| None`, `invocation_state` | `tool_use`, `selected_tool`, `cancel_tool: bool \| str` |
| `AfterToolCallEvent` | `tool_use`, `selected_tool`, `result: ToolResult`, `exception: Exception \| None`, `cancel_message: str \| None`, `duration: float \| None` | `result`, `retry: bool` |
| `MessageAddedEvent` | `message: Message` | none |
| `AgentInitializedEvent` | (agent only) | none (sync callbacks only) |

### Data shapes (`strands.types`)

```python
ToolUse    = TypedDict: {"toolUseId": str, "name": str, "input": Any}
ToolResult = TypedDict: {"toolUseId": str, "status": Literal["success", "error"],
                         "content": list[ToolResultContent]}   # ToolResultContent keys: text | json | image | document
Message    = TypedDict: {"role": Literal["user", "assistant"], "content": list[ContentBlock]}
ContentBlock keys: text, toolUse, toolResult, reasoningContent, image, document, cachePoint, ...
AgentResult (dataclass): stop_reason, message, metrics, state, interrupts, structured_output, checkpoint
StopReason: "end_turn" | "tool_use" | "max_tokens" | "limit_turns" | "limit_total_tokens" | "cancelled" | ...
```

### The agent, as hooks see it (`event.agent`)

- `agent.messages: list[Message]`: the conversation, mutable in place (edits persist).
- `agent.system_prompt: str | None`: a property with a setter; HIVE's prompt ends with the absolute working directory.
- `agent.state`: per-run key/value store, `get(key=None)`, `set(key, value)` (JSON-serializable values), `delete(key)`.
- `agent.tool_names: list[str]`, `agent.hooks: HookRegistry`, `agent.cancel_signal: threading.Event`.
- `agent.model` and `agent.aux_model`: **read only for extensions**. Assigning either, or calling
  `agent.model.update_config(...)`, is `model_mismatch`.
- `agent.conversation_manager`: chosen by `[valves.context]` (prefer that). It may still be replaced in
  `init_agent` by a subclass of `strands.agent.conversation_manager.ConversationManager`, but the hooks of
  the manager it replaces stay registered:

```python
class ConversationManager(ABC):
    def __init__(self) -> None: ...      # call super().__init__()
    @abstractmethod
    def apply_management(self, agent: "Agent", **kwargs: Any) -> None: ...                       # after each invocation
    @abstractmethod
    def reduce_context(self, agent: "Agent", e: Exception | None = None, **kwargs: Any) -> None: ...  # on overflow (e set)

class SlidingWindowConversationManager(ConversationManager):   # HIVE's default
    def __init__(self, window_size: int = 40, should_truncate_results: bool = True, *,
                 per_turn: bool | int = False, pin_first: int | None = None, proactive_compression=None): ...
```

### Packages and several items per extension

An extension can be a package, `extensions/<name>/__init__.py`, with helper modules and data files
next to it. HIVE imports it under a private module name and never puts the directory on `sys.path`,
so helpers are imported relatively and data is read from the package's own path:

```python
# extensions/policy/__init__.py
from pathlib import Path

from strands.interventions import Deny, InterventionHandler, Proceed
from strands.plugins import Plugin

from .rules import is_blocked  # extensions/policy/rules.py

BLOCKED = (Path(__file__).parent / "blocked.txt").read_text().split()


class NoBlocked(InterventionHandler):
    name = "policy:no-blocked"  # every item is named "<extension>" or "<extension>:<anything>"

    def before_tool_call(self, event, **kwargs):
        command = str(event.tool_use["input"].get("command", ""))
        return Deny(reason="blocked by policy") if is_blocked(command, BLOCKED) else Proceed()


class Policy(Plugin):
    name = "policy"


def extension():
    return [Policy(), NoBlocked()]  # one Plugin, or a list of Plugins and InterventionHandlers
```

Only the pinned Strands venv and your own files can be imported; there is no install step.

### Intervention handlers (`from strands.interventions import ...`)

`InterventionHandler` subclasses override any of `before_invocation`, `before_model_call`,
`after_model_call`, `before_tool_call`, `after_tool_call` (each `(self, event, **kwargs)`, sync or
async) and return an action. Handlers are evaluated in the order returned, and a `Deny` short-circuits
the rest. Strands registers them at `HookOrder.INTERVENTION_INPUT` (before events) and
`HookOrder.INTERVENTION_OUTPUT` (after events): see `hooks/registry.py` and `interventions/registry.py`.

| Action | Effect |
|---|---|
| `Proceed()` | nothing |
| `Deny(reason=...)` | cancels the tool call (the model sees `reason`), or the model call or invocation |
| `Guide(feedback=...)` | before a tool call: cancels it with the feedback; before a model call: adds the feedback as a user message; after a model call: **discards the reply and calls the model again** (no retry cap: bound it yourself, every call is billed) |
| `Transform(apply=fn)` | `fn(event)` edits the event in place |
| `Confirm(...)` | asks a human to approve; a headless trial has none, so the run ends unanswered (`agent_error`). Don't use it. |

A handler that raises ends the run as `extension_error` (`on_error = "throw"`, the default).

### Building agents: sub-agents, Swarm, Graph

An extension may build any number of `Agent`s, in `init_agent`, in a hook or in a tool, and run them
as sub-agents, `agent.as_tool()`, a `Swarm`, a `Graph`, or through the SDK's `make_subagent()` tool.
HIVE patches `Agent` itself, so every agent built anywhere in the run, including the ones the SDK
builds for you (the subagent tool's children, `GoalLoop`'s judge, the LLM steering agent):

- **gets the experiment's model when you pass none.** Don't pass one: any other model object or a model
  id string is `model_mismatch`, and so is an `aux_model` other than the experiment's;
- **is refused** (`harness_load_error` while loading, `extension_error` from a hook) if given a
  `session_manager`, `memory_manager`, `storage`, `sandbox`, `load_tools_from_directory=True` or a
  `retry_strategy` other than `None`: those are the experiment's;
- gets HIVE's retry, the shared sandbox (so its shell commands are stopped at the time limit too) and
  no printing callback;
- gets HIVE's hooks: its own label (its `name`, or `agent`), on every trace line and every `model_call`;
  the model check around every call; and a turn cap at the experiment's `max_turns` per invocation.
  An agent over the cap gets a final message saying so instead of another model call;
- has its conversation saved to `messages/<label>.json` when the run ends.

Every model call of every agent counts against the trial's model-call cap: a sub-agent spends from the
same budget as the entry agent. Agents built in a tool run while that tool runs; a tool that raises
only gives the model an error result, but a model check that fails inside it still makes the trial
`model_mismatch`.

```python
# extensions/second_opinion.py
from strands import Agent, tool
from strands.plugins import Plugin


class SecondOpinion(Plugin):
    name = "second_opinion"

    @tool  # offered to the model only if "second_opinion" is listed in the tools valve
    def second_opinion(self, question: str) -> str:
        """Ask a fresh reviewer agent, without this conversation's history, for an independent answer."""
        reviewer = Agent(name="reviewer", system_prompt="You check answers. Reply with the correct one.")
        return str(reviewer(question))


def extension():
    return SecondOpinion()
```

Multi-agent constructors (full signatures in `context/reference/strands/multiagent/`):

```python
from strands.multiagent import GraphBuilder, Swarm
from strands.vended_tools import make_subagent

Swarm(nodes: list[Agent], *, entry_point: Agent | None = None, max_handoffs: int = 20, max_iterations: int = 20,
      execution_timeout: float = 900.0, node_timeout: float = 300.0, repetitive_handoff_detection_window: int = 0,
      repetitive_handoff_min_unique_agents: int = 0, hooks=None, plugins=None)   # strands.session: not importable
builder = GraphBuilder(); builder.add_node(agent, "id"); builder.add_edge("a", "b", condition=None)
builder.set_entry_point("a"); graph = builder.build()                              # then: await graph.invoke_async(task)
make_subagent(...)   # an AgentTool named "subagent"; register it in init_agent:
                     # agent.tool_registry.register_tool(make_subagent()), and list "subagent" in tools
```

Keep a Swarm's or Graph's timeouts under the trial's time limit: the trial is killed at its limit,
whatever the Swarm's own settings.

