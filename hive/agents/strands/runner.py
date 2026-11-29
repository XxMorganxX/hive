"""HIVE's Strands runner: one trial, run inside the Strands venv (.venvs/strands).

hive/agents/strands/adapter.py starts it as `python -I runner.py <trace_dir>/run_spec.json`,
with the trial workdir as the working directory and the model endpoint as one JSON line on
stdin, {"endpoint": {"base_url": "...", "api_key": "<per-trial token>"}} or {"endpoint": null}.
It imports only the standard library,
strands and openai, never hive: it runs under the framework's interpreter, where hive is not
installed, and candidate code must never share a process with the controller. What it owes
the controller is the runner protocol (hive/agents/runner_protocol.py):

- trace.jsonl, appended as the run goes: one "model_call" line per provider response, with
  the model the provider reported, the usage (input_tokens excluding cache reads) and the
  label of the agent that made the call, plus HIVE's own event lines (hooks, tools, messages,
  each naming its agent) as evidence for the overseer;
- messages.json (the entry agent's conversation) and messages/<label>.json (every other
  agent's, after each of its invocations), written when the run ends (P6);
- result.json, written once at the end: status, final text, error class, a load record for
  every extension file, and extension code that threw during the run;
- child_pgids.txt: the process group of every shell the tools start, which Strands puts in
  sessions of its own; the controller kills them when the trial ends.

It catches everything, SystemExit and other BaseExceptions from extension code included, and
always writes result.json, unless it is killed (or run_spec.json, which names result.json, is
unreadable). The "extensions" key is written only once the load phase has run, so a failure
before it is never mistaken for every extension failing to load.

The endpoint. For the openai provider every model request goes to the controller's model
gateway (hive/gateway): the OpenAI client is built with the endpoint's base_url and its
per-trial token as api_key, and never sees the provider's real key, which stays in the
controller. The gateway enforces the frozen model and effort (P3) and bills each call (P12);
an openai run without an endpoint fails as provider_error rather than look for a key. The
runner reads stdin to EOF first thing, before any candidate code is imported, then points fd 0
at /dev/null. The token goes to the client's constructor and never into os.environ, and every
shell and python_repl command runs under `env -i` with only SHELL_ENV_VARIABLES, so neither a
child process nor `ps eww` of the runner shows it. Extension code shares this process and
could dig the token out of the client object, but the token only reaches the gateway, which
polices and bills whatever is sent with it, and it is revoked when the trial ends.

Agents. The entry agent is built from the run spec: its prompt, tools, [valves.context] and
[valves.tool_execution], the extensions' plugins and intervention handlers. Each declarative
role (agents/<role>/) is built next, with its own prompt, tools and context, and given to the
entry agent as a tool named after it. Any other agent comes from candidate code or the SDK.
Every Agent built in this process goes through AgentGuard (Agent.__init__ is patched): the
experiment's model, HIVE's retry and sandbox, HIVE's hooks with the agent's label and a turn
cap, locked options refused, and its messages kept for the end of the run.

Tools. Tool names are unique: an extension tool named like a vended tool, a role or another
extension's tool is harness_load_error, never a silent replacement. Once the entry agent is
built its tool set is fixed, so a tool registered (or replaced) during the run is refused, and
the run ends as extension_error.

Model integrity (P3). The gateway is the boundary; what follows is the in-process second line,
detection rather than a sandbox. Strands builds a BedrockModel for a model id string, and
merely constructing one probes AWS, so BedrockModel is disabled outright, and AgentGuard
refuses a model id before Strands gets that far. The OpenAI provider never reports which model
answered (it ignores chunk.model), so the OpenAI client is wrapped to record it, with its
usage, in trace.jsonl. Extensions run in this process and can replace any agent's model or
aux_model, so HIVE's hooks check every agent's model objects and the model's config around
every model call, and the aux_model setter refuses any other model.

Extensions. Each extensions/<name>.py, or package extensions/<name>/__init__.py, defines
`extension()` returning a strands Plugin named <name>, or a list of Plugins and intervention
handlers named <name> or <name>:<anything>. Every hook callback an extension registers (via
@hook, agent.add_hook or a HookProvider in init_agent) is wrapped so a throw is recorded with
the extension's path before it aborts the run, and every hook and tool is attributed to the
extension that registered it, which is what the load report's `registered` lists.

The test-only "scripted" provider replays model turns from run_spec["script_file"]:
    {"turns": [turn, ...]}, where a turn is
    - a list of blocks, {"text": str} or {"tool": name, "input": {...}};
    - or {"blocks": [...], "model": "<reported model>", "usage": {"input_tokens",
      "output_tokens", "cache_read_tokens"}}, input_tokens counted the way OpenAI counts
      prompt_tokens (cache reads included);
    - or {"error": {"kind": "rate_limit" | "server_error" | "connection" | "context_overflow"
      | "runtime", "code": str, "message": str}}, raised as the OpenAI provider would.
"""

from __future__ import annotations

import sys

# Importing candidate extensions must not write __pycache__ into the candidate directory, and
# -I ignores PYTHONDONTWRITEBYTECODE, so say it here before anything is imported.
sys.dont_write_bytecode = True

import asyncio  # noqa: E402
import contextvars  # noqa: E402
import functools  # noqa: E402
import importlib.util  # noqa: E402
import inspect  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402
from collections.abc import AsyncGenerator, Iterator  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

TEXT_LIMIT = 4000  # characters of a tool input, tool result or message kept in a trace line
ERROR_TEXT_LIMIT = 2000
COMPLETED_STOP_REASONS = ("end_turn", "stop_sequence")
# The whole environment of every shell command. HIVE_TRIAL_ID is the process helper's trial
# marker (hive/agents/process.py): a command that daemonizes is still found and killed by it.
# The proxy variables are set only in a container (hive/sandbox), where they point at the
# deny-and-log egress proxy, so a shell command's denied request is recorded on the trial.
PROXY_ENV_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy",
                       "no_proxy")  # fmt: skip
SHELL_ENV_VARIABLES = ("PATH", "HOME", "LANG", "HIVE_TRIAL_ID", *PROXY_ENV_VARIABLES)

# The neutral lifecycle ids (hive.contracts.LIFECYCLE_POINTS, copied: this file can't import
# hive), in the contract's order, and the Strands events that hook each one.
LIFECYCLE_ORDER = ("before_run", "system_prompt", "before_model_call", "after_model_call", "wrap_model_call",
                   "before_tool_call", "after_tool_call", "register_tool", "compaction", "after_run")  # fmt: skip
EVENT_POINTS = {
    "BeforeInvocationEvent": "before_run",
    "BeforeModelCallEvent": "before_model_call",
    "AfterModelCallEvent": "after_model_call",
    "BeforeToolCallEvent": "before_tool_call",
    "BeforeToolsEvent": "before_tool_call",
    "AfterToolCallEvent": "after_tool_call",
    "AfterToolsEvent": "after_tool_call",
    "AfterInvocationEvent": "after_run",
}


# The label of the agent whose loop is running in this context ("main" for the entry agent, a
# role's name, or a derived label for any other agent). Set by HIVE's hooks before every model
# call, so each model_call line names the agent that spent it (P12: tokens per agent call).
# Child agents run in a copy of their parent's context, so a child never relabels its parent.
CURRENT_AGENT: contextvars.ContextVar[str | None] = contextvars.ContextVar("hive_agent", default=None)
ANONYMOUS_AGENT_LABEL = "agent"
STRANDS_DEFAULT_AGENT_NAME = "Strands Agents"  # strands.agent.agent._DEFAULT_AGENT_NAME
# A handler's overridden InterventionHandler method -> the lifecycle point it hooks.
INTERVENTION_POINTS = {
    "before_invocation": "before_run",
    "before_model_call": "before_model_call",
    "after_model_call": "after_model_call",
    "before_tool_call": "before_tool_call",
    "after_tool_call": "after_tool_call",
}


class RunnerError(Exception):
    """A failure this runner classifies itself, with one of the contract's error classes."""

    def __init__(self, error_class: str, message: str):
        super().__init__(message)
        self.error_class = error_class


class BedrockDisabled(RuntimeError):
    """Raised by BedrockModel.__init__: HIVE never lets Strands fall back to Bedrock (P3)."""


class ModelSwitched(RuntimeError):
    """Raised by HIVE's model guard when the agent's model is not the experiment's (P3)."""


class AgentRefused(RuntimeError):
    """Raised by HIVE's Agent guard for an option the experiment locks (isolation, spend)."""


class ScriptExhausted(RuntimeError):
    """The scripted model was asked for more turns than the script holds."""


class ToolRefused(RuntimeError):
    """HIVE refused a tool registration: a name already taken, or a tool added during the run."""

    def __init__(self, message: str, record: ExtensionRecord | None = None):
        super().__init__(message)
        self.record = record  # the extension to blame, when one is known


# --- trace -----------------------------------------------------------------------------------


class Trace:
    """trace.jsonl, appended line by line so a killed run still leaves its usage behind."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def write(self, kind: str, **fields: Any) -> None:
        line = json.dumps({"type": kind, **fields}, default=str)
        with self.lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def model_call(self, model: str, input_tokens: int, output_tokens: int, cache_read_tokens: int,
                   requested: str | None = None) -> None:  # fmt: skip
        usage = {
            # Providers count cache reads inside the prompt tokens; the protocol keeps them apart.
            "input_tokens": max(0, input_tokens - cache_read_tokens),
            "output_tokens": output_tokens,
            "cache_read_tokens": cache_read_tokens,
            "cache_write_tokens": 0,
        }
        self.write("model_call", model=model, requested=requested, usage=usage, agent=CURRENT_AGENT.get())


def clip(value: Any, limit: int = TEXT_LIMIT) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= limit else text[:limit] + f"... [{len(text) - limit} more characters]"


def describe(error: BaseException) -> str:
    return clip(f"{type(error).__name__}: {error}", ERROR_TEXT_LIMIT)


# --- extension records and attribution --------------------------------------------------------


@dataclass
class ExtensionRecord:
    path: str  # candidate-relative: "extensions/guard.py", or "extensions/policy" for a package
    file: str  # absolute: the file, or the package directory
    loaded: bool = False
    error: str | None = None
    plugins: list[Any] = field(default_factory=list)
    handlers: list[Any] = field(default_factory=list)  # InterventionHandlers, given to the entry agent
    points: set[str] = field(default_factory=set)
    tools: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        """What every plugin and handler it returns is named after: the file's stem or the package's directory."""
        path = Path(self.file)
        return path.name if self.is_package else path.stem

    @property
    def is_package(self) -> bool:
        return Path(self.file).is_dir()

    def owns(self, filename: str) -> bool:
        """Whether code in `filename` is this extension's: the file itself, or any file in the package."""
        real, own = os.path.realpath(filename), os.path.realpath(self.file)
        return real == own or (self.is_package and real.startswith(own + os.sep))

    def registered(self, active_tools: set[str]) -> list[str]:
        tools = [name for name in self.tools if name in active_tools]
        points = set(self.points) | ({"register_tool"} if tools else set())
        return [point for point in LIFECYCLE_ORDER if point in points] + [f"tool:{name}" for name in tools]

    def as_json(self, active_tools: set[str]) -> dict[str, Any]:
        registered = self.registered(active_tools) if self.loaded else []
        return {"path": self.path, "loaded": self.loaded, "error": self.error, "registered": registered}


class Attribution:
    """Which extension file registered which hook or tool, and what extension code threw.

    While an extension plugin is being attached (its init_agent, then its @hook and @tool
    registration), everything registered belongs to it. Outside that window, a callback is
    attributed by the file its code lives in.
    """

    def __init__(self, records: list[ExtensionRecord], trace: Trace):
        self.records = records
        self.trace = trace
        self.current: ExtensionRecord | None = None
        self.runtime_errors: list[str] = []
        self.recorded: list[BaseException] = []  # each throw once, however many wrappers it passes
        # (id(registry), tool name) -> the extension that registered it, per registry, so a
        # sub-agent's own registry never clashes with the agent's.
        self.tool_owners: dict[tuple[int, str], ExtensionRecord] = {}
        self.agent_registry: Any = None  # the built agent's ToolRegistry; set once the tools are fixed
        self.allowed_tools: set[str] = set()

    def record_for(self, filename: str | None) -> ExtensionRecord | None:
        """The extension whose code lives in `filename`, if any."""
        if not filename:
            return None
        return next((record for record in self.records if record.owns(filename)), None)

    def owner_of(self, callback: Any) -> ExtensionRecord | None:
        if self.current is not None:
            return self.current
        return self.record_for(code_file(callback))

    def record_throw(self, record: ExtensionRecord, where: str, error: BaseException) -> None:
        if any(error is seen for seen in self.recorded):
            return
        self.recorded.append(error)
        message = f"{record.path}: {where} raised {describe(error)}"
        if message not in self.runtime_errors:
            self.runtime_errors.append(message)
            self.trace.write("extension_error", path=record.path, where=where, error=describe(error),
                             traceback=clip("".join(traceback.format_exception(error)), ERROR_TEXT_LIMIT))  # fmt: skip

    def file_on_stack(self, errors: list[BaseException]) -> tuple[ExtensionRecord, BaseException] | None:
        """The first of these errors (outermost first) whose traceback runs through extension code,
        with that extension: the extension's own error, not whatever it was handling."""
        for error in errors:
            for frame in reversed(traceback.extract_tb(error.__traceback__)):
                record = self.record_for(frame.filename)
                if record is not None:
                    return record, error
        return None

    def extension_running_now(self) -> ExtensionRecord | None:
        for frame in reversed(traceback.extract_stack()):
            record = self.record_for(frame.filename)
            if record is not None:
                return record
        return None

    def refuse_run_time_tool(self, name: str) -> None:
        """Raise ToolRefused for a tool added to the built agent; record it against the extension."""
        reason = (f"would replace the tool already named {name!r}" if name in self.allowed_tools
                  else f"is not in the tools valve {sorted(self.allowed_tools)}")  # fmt: skip
        record = self.extension_running_now()
        error = ToolRefused(f"tool {name!r} was registered during the run and {reason}; the tools are fixed "
                            "once the agent is built", record)  # fmt: skip
        self.trace.write("tool_refused", name=name, path=record.path if record else None, reason=reason)
        if record is not None:
            self.record_throw(record, "registering a tool during the run", error)
        raise error


def code_file(callback: Any) -> str | None:
    target = getattr(callback, "__func__", callback)
    target = inspect.unwrap(target) if callable(target) else target
    while isinstance(target, functools.partial):
        target = target.func
    code = getattr(target, "__code__", None)
    if code is None:
        code = getattr(getattr(type(target), "__call__", None), "__code__", None)
    return code.co_filename if code is not None else None


def install_guards(attribution: Attribution, guard: AgentGuard) -> None:
    """Patch Strands before any candidate code is imported. Each patch says why in place."""
    from strands import Agent
    from strands.hooks import HookRegistry
    from strands.hooks._type_inference import infer_event_types
    from strands.interrupt import InterruptException
    from strands.models.bedrock import BedrockModel
    from strands.tools.registry import ToolRegistry

    # Strands builds a BedrockModel for Agent() with no model, a string model or aux_model, and
    # merely constructing one probes AWS. Nothing in a HIVE run may use any model but the
    # experiment's, so refuse it outright, before it can touch the network.
    def refuse_bedrock(self: Any, *args: Any, **kwargs: Any) -> None:
        attribution.trace.write("bedrock_blocked")
        raise BedrockDisabled(
            "BedrockModel is disabled by HIVE: Strands builds it when no model is given, and the experiment "
            "fixes the model (pass model=agent.model to any sub-agent)"
        )

    BedrockModel.__init__ = refuse_bedrock

    original_add_callback = HookRegistry.add_callback

    def add_callback(self: Any, event_type: Any, callback: Any, *, order: float = 0) -> None:
        record = attribution.owner_of(callback)
        if record is None:
            return original_add_callback(self, event_type, callback, order=order)
        types = event_type if isinstance(event_type, list) else [event_type] if event_type else None
        if types is None:
            types = infer_event_types(callback)  # raises as add_callback itself would
        names = [getattr(kind, "__name__", str(kind)) for kind in types]
        record.points.update(EVENT_POINTS[name] for name in names if name in EVENT_POINTS)
        where = f"{'/'.join(names)} hook {getattr(callback, '__qualname__', repr(callback))}"

        # Wrapped with functools.wraps, so Strands' own type-hint inference still sees the original.
        # BaseException, not Exception: a CancelledError, SystemExit or bare BaseException from a
        # hook is still the extension failing, and Strands' tool executor would swallow it unseen.
        if inspect.iscoroutinefunction(callback):

            @functools.wraps(callback)
            async def guarded(event: Any) -> Any:
                try:
                    return await callback(event)
                except InterruptException:
                    raise  # Strands' human-in-the-loop control flow, not a failure
                except BaseException as error:  # noqa: BLE001 - recorded, then re-raised unchanged
                    task = asyncio.current_task()
                    # A CancelledError while the task is being cancelled is Strands stopping the
                    # hook, not the hook failing; one raised by the hook itself is its own.
                    if not (isinstance(error, asyncio.CancelledError) and task is not None and task.cancelling()):
                        attribution.record_throw(record, where, error)
                    raise
        else:

            @functools.wraps(callback)
            def guarded(event: Any) -> Any:
                try:
                    return callback(event)
                except InterruptException:
                    raise
                except BaseException as error:  # noqa: BLE001 - recorded, then re-raised unchanged
                    attribution.record_throw(record, where, error)
                    raise

        return original_add_callback(self, types, guarded, order=order)

    HookRegistry.add_callback = add_callback

    # Strands lets a @tool silently replace a same-named tool (it supports hot reload), and lets
    # a hook register tools mid-run. HIVE allows neither: names are unique, and the built
    # agent's tools are fixed, so the tools valve and the load report stay true.
    original_register_tool = ToolRegistry.register_tool
    original_replace = ToolRegistry.replace

    def register_tool(self: Any, tool: Any) -> None:
        name = tool.tool_name
        if self is attribution.agent_registry:
            attribution.refuse_run_time_tool(name)
        record = attribution.current
        owner = attribution.tool_owners.get((id(self), name))
        if name in self.registry and (record is not None or owner is not None):
            holder = owner.path if owner is not None else "a vended tool"
            raise ToolRefused(f"the tool name {name!r} is already taken by {holder}; tool names must be unique "
                              "across the vended tools and every extension", record or owner)  # fmt: skip
        original_register_tool(self, tool)
        if record is not None:
            record.tools.append(name)
            attribution.tool_owners[(id(self), name)] = record

    def replace(self: Any, new_tool: Any) -> None:
        name = new_tool.tool_name
        if self is attribution.agent_registry:
            attribution.refuse_run_time_tool(name)
        record = attribution.current
        if record is not None and attribution.tool_owners.get((id(self), name)) is not record:
            raise ToolRefused(f"{record.path} may not replace the tool {name!r}; register a tool of its own name", record)
        original_replace(self, new_tool)

    ToolRegistry.register_tool = register_tool
    ToolRegistry.replace = replace

    # Every Agent the process builds goes through AgentGuard.prepare: the entry agent and roles
    # (this runner), sub-agents, Swarm and Graph nodes (extension code), and the agents Strands
    # builds itself (the subagent tool's children, GoalLoop's judge, the LLM steering agent,
    # Swarm's placeholder node). Patching the class reaches them all, wherever they are built.
    original_init = Agent.__init__
    signature = inspect.signature(original_init)

    @functools.wraps(original_init)
    def guarded_init(self: Any, *args: Any, **kwargs: Any) -> None:
        arguments = dict(signature.bind(self, *args, **kwargs).arguments)
        del arguments["self"]
        label, parent = guard.prepare(arguments)
        # Building an agent inside an extension's init_agent must not attribute the new agent's
        # own hooks and tools (HIVE's, the SDK's) to that extension: its code is found by file.
        # Without an open window (the entry agent opens them itself), there is nothing to restore,
        # and a failing build must leave the window its extension opened, so the load report blames it.
        window = attribution.current
        if window is not None:
            attribution.current = None
        try:
            original_init(self, **arguments)
        finally:
            if window is not None:
                attribution.current = window
        guard.agents.append(BuiltAgent(label=label, parent=parent, agent=self))

    Agent.__init__ = guarded_init

    # aux_model has a public setter; any model but the experiment's would make side calls
    # (summaries, judges, steering) on another model (P3).
    aux_model = Agent.aux_model

    def set_aux_model(self: Any, value: Any) -> None:
        guard.check_model_object(value, "agent.aux_model")
        aux_model.fset(self, value)

    Agent.aux_model = property(aux_model.fget, set_aux_model, doc=aux_model.__doc__)


# --- loading ---------------------------------------------------------------------------------


def load_extension(record: ExtensionRecord, index: int) -> None:
    """Import one extension on its own and call its entry point. Never raises.

    A package (extensions/<name>/__init__.py) is imported as a package under a private module
    name, so its helpers import relatively (`from .rules import x`). Its directory is never put
    on sys.path: a candidate file named like a real module (json.py) can't shadow it.

    extension() returns one item or a list: strands Plugins and InterventionHandlers, each
    named after the extension (`<name>`, or `<name>:<anything>`), so every hook and tool they
    register is attributed to it and the load report stays true."""
    from strands.interventions import InterventionHandler
    from strands.plugins import Plugin

    module_name = f"hive_candidate_extension_{index}_{re.sub(r'[^0-9A-Za-z_]', '_', record.name)}"
    try:
        if record.is_package:
            spec = importlib.util.spec_from_file_location(module_name, Path(record.file) / "__init__.py",
                                                          submodule_search_locations=[record.file])  # fmt: skip
        else:
            spec = importlib.util.spec_from_file_location(module_name, record.file)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot import {record.file}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        entry = getattr(module, "extension", None)
        if not callable(entry):
            raise TypeError("the extension defines no callable extension()")
        returned = entry()
        items = list(returned) if isinstance(returned, list | tuple) else [returned]
        if not items:
            raise TypeError("extension() returned no Plugin or InterventionHandler")
        names: set[str] = set()
        for item in items:
            if not isinstance(item, Plugin | InterventionHandler):
                raise TypeError(f"extension() returned {type(item).__name__}, not an instance of a "
                                "strands.plugins.Plugin or strands.interventions.InterventionHandler subclass")  # fmt: skip
            if item.name != record.name and not item.name.startswith(f"{record.name}:"):
                raise ValueError(f"{type(item).__name__} is named {item.name!r}; name it {record.name!r} or "
                                 f"'{record.name}:<anything>', after its extension")  # fmt: skip
            if item.name in names:
                raise ValueError(f"extension() returned two items named {item.name!r}")
            names.add(item.name)
    except BaseException as error:  # noqa: BLE001 - a candidate file failing in any way is a load failure
        if isinstance(error, KeyboardInterrupt):
            raise
        record.error = describe(error)
        return
    record.plugins = [item for item in items if isinstance(item, Plugin)]
    record.handlers = [item for item in items if isinstance(item, InterventionHandler)]
    for handler in record.handlers:  # InterventionRegistry hooks only the methods a handler overrides
        record.points.update(point for method, point in INTERVENTION_POINTS.items()
                             if getattr(type(handler), method) is not getattr(InterventionHandler, method))  # fmt: skip
    record.loaded = True


def attach_window(plugin: Any, record: ExtensionRecord | None, attribution: Attribution) -> None:
    """Make the plugin's init_agent open its attribution window (None closes it)."""
    original = plugin.init_agent

    if inspect.iscoroutinefunction(original):

        async def init_agent(agent: Any) -> None:
            attribution.current = record
            return await original(agent)
    else:

        def init_agent(agent: Any) -> Any:
            attribution.current = record
            return original(agent)

    plugin.init_agent = init_agent


def end_of_extensions_plugin() -> Any:
    from strands.plugins import Plugin

    class EndOfExtensions(Plugin):
        """Attached after the extensions, so the SDK's own plugins are never attributed to one."""

        name = "hive:end-of-extensions"

    return EndOfExtensions()


# --- models ----------------------------------------------------------------------------------


def read_stdin() -> str:
    """The adapter's input, read to EOF. fd 0 is then /dev/null, so no child inherits the pipe."""
    try:
        text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    except (AttributeError, OSError, ValueError):  # no stdin at all, or it was already closed
        text = ""
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.close(devnull)
    return text


ENDPOINT_FIELDS = ("base_url", "api_key")


def parse_endpoint(text: str) -> dict[str, str] | None:
    """{"endpoint": {"base_url", "api_key"}} or {"endpoint": null} from stdin; empty input is no endpoint."""
    if not text.strip():
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and set(data) == {"endpoint"}:
        endpoint = data["endpoint"]
        if endpoint is None:
            return None
        if (isinstance(endpoint, dict) and set(endpoint) == set(ENDPOINT_FIELDS)
                and all(isinstance(endpoint[name], str) and endpoint[name] for name in ENDPOINT_FIELDS)):  # fmt: skip
            return dict(endpoint)
    # Never echo the input: it holds a token.
    raise RunnerError("agent_error", 'the runner\'s stdin must be one JSON line {"endpoint": {"base_url": ..., '
                                     '"api_key": ...}} or {"endpoint": null}')  # fmt: skip


def make_model(spec: dict[str, Any], trace: Trace, endpoint: dict[str, str] | None) -> Any:
    config = spec["model"]
    if config["provider"] == "scripted":
        return make_scripted_model(json.loads(Path(spec["script_file"]).read_text(encoding="utf-8")), config["id"], trace)
    if config["provider"] == "openai":
        import openai
        from strands.models.openai import OpenAIModel

        if endpoint is None:
            raise RunnerError("provider_error", "no model endpoint was given; the openai provider only talks to "
                                                "HIVE's model gateway, never to the provider with a key of its own")  # fmt: skip
        # Both are passed explicitly, never through os.environ, which every child would inherit
        # (and which the client would otherwise read OPENAI_API_KEY / OPENAI_BASE_URL from).
        # max_retries=0: HIVE's retry strategy is the only retry layer, so attempts don't multiply.
        client = RecordingOpenAIClient(
            openai.AsyncOpenAI(base_url=endpoint["base_url"], api_key=endpoint["api_key"], max_retries=0), trace
        )
        params = {"reasoning_effort": config["reasoning_effort"]} if config.get("reasoning_effort") else {}
        return OpenAIModel(client=client, model_id=config["id"], params=params)
    raise RunnerError("agent_error", f"unknown model provider {config['provider']!r}")


class RecordingOpenAIClient:
    """An AsyncOpenAI wrapper that records the model the provider reports on every response.

    Strands' OpenAIModel reads only `choices` and `usage` from the stream and drops
    `chunk.model`, so without this the run could not show which model actually answered (P3).
    Both of Strands' request paths are wrapped: `chat.completions.create` (the agent loop and
    every summary) and `beta.chat.completions.parse` (Agent.structured_output).
    """

    def __init__(self, client: Any, trace: Trace):
        self._client = client
        self.chat = _Namespace(client.chat, completions=RecordingCompletions(client.chat.completions, trace))
        beta_chat = client.beta.chat
        self.beta = _Namespace(client.beta, chat=_Namespace(beta_chat, completions=RecordingCompletions(
            beta_chat.completions, trace)))  # fmt: skip

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


class _Namespace:
    """The recording replacements for some attributes of `inner`; every other attribute is inner's."""

    def __init__(self, inner: Any, **attributes: Any):
        self._inner = inner
        self.__dict__.update(attributes)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class RecordingCompletions:
    def __init__(self, completions: Any, trace: Trace):
        self._completions = completions
        self._trace = trace

    async def create(self, **request: Any) -> Any:
        response = await self._completions.create(**request)
        if not request.get("stream"):
            recorder = UsageRecorder(self._trace, request.get("model"))
            recorder.see(response)
            recorder.finish()
            return response
        return RecordingStream(response, UsageRecorder(self._trace, request.get("model")))

    async def parse(self, **request: Any) -> Any:
        response = await self._completions.parse(**request)
        recorder = UsageRecorder(self._trace, request.get("model"))
        recorder.see(response)
        recorder.finish()
        return response

    def __getattr__(self, name: str) -> Any:
        return getattr(self._completions, name)


class UsageRecorder:
    """Collects the reported model and usage of one response and writes its model_call line(s)."""

    def __init__(self, trace: Trace, requested: str | None):
        self.trace = trace
        self.requested = requested
        self.models: list[str] = []
        self.usage: Any = None
        self.finished = False

    def see(self, chunk: Any) -> None:
        model = getattr(chunk, "model", None)
        if model and model not in self.models:
            self.models.append(str(model))
        if getattr(chunk, "usage", None):
            self.usage = chunk.usage

    def finish(self) -> None:
        if self.finished or not self.models:  # nothing came back: no response, no spend
            return
        self.finished = True
        usage = self.usage
        details = getattr(usage, "prompt_tokens_details", None)
        cached = int(getattr(details, "cached_tokens", 0) or 0)
        self.trace.model_call(self.models[0], int(getattr(usage, "prompt_tokens", 0) or 0),
                              int(getattr(usage, "completion_tokens", 0) or 0), cached, self.requested)  # fmt: skip
        for other in self.models[1:]:  # a stream that changed model midway: every name is checked
            self.trace.model_call(other, 0, 0, 0, self.requested)


class RecordingStream:
    """Passes a streamed response through unchanged, recording each chunk. Strands iterates it
    twice (up to finish_reason, then the rest for usage), so it keeps one inner iterator."""

    def __init__(self, response: Any, recorder: UsageRecorder):
        self._response = response
        self._recorder = recorder
        self._iterator: Any = None

    def __aiter__(self) -> RecordingStream:
        if self._iterator is None:
            self._iterator = self._response.__aiter__()
        return self

    async def __anext__(self) -> Any:
        try:
            chunk = await self._iterator.__anext__()
        except BaseException:  # StopAsyncIteration at the end, or the stream failing midway
            self._recorder.finish()
            raise
        self._recorder.see(chunk)
        return chunk

    def __getattr__(self, name: str) -> Any:
        return getattr(self._response, name)


def make_scripted_model(script: dict[str, Any], model_id: str, trace: Trace) -> Any:
    from strands.models.model import Model

    class ScriptedModel(Model):
        """A minimal strands Model that replays scripted turns, for HIVE's offline tests."""

        def __init__(self) -> None:
            self.config = {"model_id": model_id}
            self.turns = list(script.get("turns", []))

        def update_config(self, **model_config: Any) -> None:
            self.config.update(model_config)

        def get_config(self) -> dict[str, Any]:
            return self.config

        async def structured_output(
            self, output_model: Any, prompt: Any, system_prompt: Any = None, **kwargs: Any
        ) -> AsyncGenerator[Any, None]:
            raise NotImplementedError("the scripted model has no structured output")
            yield  # pragma: no cover - makes this an async generator, as the interface requires

        async def stream(
            self, messages: Any, tool_specs: Any = None, system_prompt: Any = None, **kwargs: Any
        ) -> AsyncGenerator[dict[str, Any], None]:
            if not self.turns:
                raise ScriptExhausted("the model script has no turns left")
            turn = self.turns.pop(0)
            if isinstance(turn, dict) and "error" in turn:
                raise scripted_error(turn["error"])
            blocks = turn["blocks"] if isinstance(turn, dict) else turn
            usage = turn.get("usage", {}) if isinstance(turn, dict) else {}
            reported = turn.get("model", self.config["model_id"]) if isinstance(turn, dict) else self.config["model_id"]
            input_tokens = int(usage.get("input_tokens", 10))
            output_tokens = int(usage.get("output_tokens", 5))
            cache_read = int(usage.get("cache_read_tokens", 0))

            yield {"messageStart": {"role": "assistant"}}
            stop_reason = "end_turn"
            for index, block in enumerate(blocks):
                if "text" in block:
                    yield {"contentBlockStart": {"start": {}}}
                    yield {"contentBlockDelta": {"delta": {"text": block["text"]}}}
                else:
                    stop_reason = "tool_use"
                    tool_use = {"name": block["tool"], "toolUseId": f"scripted-{len(self.turns)}-{index}"}
                    yield {"contentBlockStart": {"start": {"toolUse": tool_use}}}
                    yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(block.get("input", {}))}}}}
                yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": stop_reason}}
            trace.model_call(reported, input_tokens, output_tokens, cache_read, self.config["model_id"])
            metadata_usage = {"inputTokens": input_tokens, "outputTokens": output_tokens,
                              "totalTokens": input_tokens + output_tokens, "cacheReadInputTokens": cache_read}  # fmt: skip
            yield {"metadata": {"usage": metadata_usage, "metrics": {"latencyMs": 1}}}

    return ScriptedModel()


def scripted_error(error: dict[str, Any]) -> Exception:
    """The exception the real OpenAI provider would raise for this failure."""
    import httpx
    import openai
    from strands.types.exceptions import ContextWindowOverflowException, ModelThrottledException

    kind = error.get("kind", "runtime")
    message = error.get("message", f"scripted {kind}")
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    default_code = "context_length_exceeded" if kind == "context_overflow" else None
    body = {"message": message, "code": error.get("code", default_code)}

    def status(cls: type, code: int) -> Exception:
        return cls(message=message, response=httpx.Response(code, request=request, json={"error": body}), body=body)

    if kind == "rate_limit":
        # OpenAIModel maps every 429, insufficient_quota included, to ModelThrottledException.
        throttled = ModelThrottledException(message)
        throttled.__cause__ = status(openai.RateLimitError, 429)
        return throttled
    if kind == "server_error":
        return status(openai.InternalServerError, 500)
    if kind == "connection":
        return openai.APIConnectionError(request=request)
    if kind == "context_overflow":
        # OpenAIModel raises ContextWindowOverflowException(str(error)) from the provider's 400.
        cause = status(openai.BadRequestError, 400)
        overflow = ContextWindowOverflowException(str(cause))
        overflow.__cause__ = cause
        return overflow
    return RuntimeError(message)


def make_retry_factory(retry: dict[str, Any]) -> Any:
    """A function returning a fresh HiveRetry per agent (a retry strategy keeps per-agent state)."""
    import openai
    from strands import ModelRetryStrategy
    from strands.types.exceptions import ModelThrottledException

    class HiveRetry(ModelRetryStrategy):
        """Few, short retries, and none for a billing failure: Strands' default of 6 attempts with
        up to 240 s backoff stalls a trial for minutes, and retrying insufficient_quota is futile."""

        def is_retryable(self, exception: Exception) -> bool:
            if quota_exhausted(exception):
                return False
            if isinstance(exception, ModelThrottledException):
                return True
            return isinstance(exception, openai.APIConnectionError | openai.InternalServerError)

    def make() -> HiveRetry:
        return HiveRetry(max_attempts=retry["max_attempts"], initial_delay=retry["initial_delay_s"],
                         max_delay=retry["max_delay_s"])  # fmt: skip

    make.retry_class = HiveRetry  # type: ignore[attr-defined]
    return make


# --- every agent -------------------------------------------------------------------------------


@dataclass
class BuiltAgent:
    label: str
    parent: str | None  # the agent whose code built it; None for one built while loading
    agent: Any
    invocations: list[Any] = field(default_factory=list)  # its messages after each invocation


class AgentGuard:
    """What every Agent in the trial process gets, and the record of every Agent built.

    `prepare` sees each Agent's constructor arguments (install_guards patches Agent.__init__):
    - the model (P3): none given means the experiment's model object; any other model object, a
      model id string (Strands would build a BedrockModel) or an aux_model other than the
      experiment's is a model problem: recorded, so the run ends model_mismatch, and raised;
    - options the experiment locks are refused (AgentRefused): a session or memory manager or
      storage (state kept outside the trial), loading tools from the working directory, another
      sandbox (commands must run where a timeout can stop them), another retry strategy (spend);
    - unless given: HIVE's retry, the shared recording sandbox, and no printing callback;
    - HiveHooks with the agent's label: its trace lines, the model guard around every model call,
      and, for any agent but the entry agent (whose run has Strands' own turn limit), a turn cap
      at the experiment's max_turns, since a sub-agent is usually invoked with no limit at all.
    Every built agent is kept, so its messages are saved when the run ends (P6).
    """

    def __init__(self, trace: Trace):
        self.trace = trace
        self.model: Any = None
        self.config: Any = None  # the model's config when it was built, as JSON
        self.problems: list[str] = []
        self.max_turns: int | None = None
        self.make_retry: Any = None
        self.sandbox: Any = None
        self.entry_label: str | None = None
        self.agents: list[BuiltAgent] = []
        self.labels: set[str] = set()
        self.pending_label: str | None = None
        self.lock = threading.Lock()  # sync tools run in worker threads, and may build agents there

    @contextmanager
    def labelled(self, label: str) -> Iterator[None]:
        """The next Agent built is labelled `label` (the entry agent, a role)."""
        self.pending_label = label
        try:
            yield
        finally:
            self.pending_label = None

    def prepare(self, arguments: dict[str, Any]) -> tuple[str, str | None]:
        """Check and complete one Agent's constructor arguments; returns its label and parent."""
        label = self.claim_label(arguments.get("name"))
        parent = CURRENT_AGENT.get()
        self.check_model_object(arguments.get("model"), f"Agent '{label}'")
        self.check_model_object(arguments.get("aux_model"), f"Agent '{label}' aux_model")
        refusal = self.refusal(arguments)
        if refusal is not None:
            self.trace.write("agent_refused", label=label, parent=parent, reason=refusal)
            raise AgentRefused(f"HIVE refused to build Agent '{label}': {refusal}")
        self.trace.write("agent_built", label=label, parent=parent, name=arguments.get("name"))
        if arguments.get("model") is None:
            arguments["model"] = self.model
        if "retry_strategy" not in arguments:
            arguments["retry_strategy"] = self.make_retry()
        if arguments.get("sandbox") is None:
            arguments["sandbox"] = self.sandbox
        arguments.setdefault("callback_handler", None)
        turn_cap = None if label == self.entry_label else self.max_turns
        arguments["hooks"] = [*(arguments.get("hooks") or []), HiveHooks(self, label, turn_cap)]
        return label, parent

    def claim_label(self, name: Any) -> str:
        """A label unique in the run, so every agent has its own messages file."""
        with self.lock:
            if self.pending_label is not None:
                base, self.pending_label = self.pending_label, None
            elif isinstance(name, str) and name and name != STRANDS_DEFAULT_AGENT_NAME:
                base = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._")[:64] or ANONYMOUS_AGENT_LABEL
            else:
                base = ANONYMOUS_AGENT_LABEL
            label, number = base, 1
            while label in self.labels:
                number += 1
                label = f"{base}-{number}"
            self.labels.add(label)
            return label

    def refusal(self, arguments: dict[str, Any]) -> str | None:
        for name, reason in (
            ("session_manager", "it persists the conversation outside the trial (isolation)"),
            ("memory_manager", "it keeps memories across runs and makes extraction calls (isolation, P12)"),
            ("storage", "it persists agent state outside the trial (isolation)"),
        ):
            if arguments.get(name) is not None:
                return f"{name}: {reason}"
        if arguments.get("load_tools_from_directory"):
            return "load_tools_from_directory: it would import code from the task's working directory (isolation)"
        sandbox = arguments.get("sandbox")
        if sandbox is not None and sandbox is not self.sandbox:
            return ("sandbox: commands run only in HIVE's host sandbox, which records every shell so a timeout "
                    "can stop it (isolation); leave sandbox unset")  # fmt: skip
        retry = arguments.get("retry_strategy")
        if retry is not None and not isinstance(retry, self.make_retry.retry_class):
            return ("retry_strategy: retries are the experiment's (P12); leave it unset for HIVE's, or pass None "
                    "for no retries")  # fmt: skip
        return None

    def check_model_object(self, value: Any, what: str) -> None:
        """Raise ModelSwitched (and record it) for any model but the experiment's object (P3)."""
        if value is None or value is self.model:
            return
        if isinstance(value, str):
            detail = f"the model id {value!r} (Strands would build a BedrockModel from it)"
        else:
            detail = f"a {type(value).__name__} that is not the experiment's model object"
        self.model_problem(f"{what} was given {detail}")

    def check_agent(self, agent: Any, label: str) -> None:
        """Around every model call: the agent still uses the experiment's model, unchanged (P3)."""
        if self.model is None:
            return
        aux = getattr(agent, "_aux_model", None)
        if agent.model is not self.model:
            self.model_problem(f"agent.model of '{label}' was replaced by {type(agent.model).__name__}")
        elif aux is not None and aux is not self.model:
            self.model_problem(f"agent.aux_model of '{label}' was replaced by {type(aux).__name__}")
        elif json.loads(json.dumps(self.model.get_config(), default=str)) != self.config:
            self.model_problem(f"the model config changed to {clip(self.model.get_config(), 500)}")

    def model_problem(self, problem: str) -> None:
        self.problems.append(problem)
        self.trace.write("model_guard", problem=problem, agent=CURRENT_AGENT.get())
        raise ModelSwitched(f"{problem}; the experiment fixes the model (P3)")

    def snapshot(self, agent: Any) -> None:
        for built in self.agents:
            if built.agent is agent:
                built.invocations.append(json.loads(json.dumps(agent.messages, default=str)))
                return


class HiveHooks:
    """HIVE's trace, model guard and turn cap for one agent (a strands HookProvider).

    AgentGuard adds it to every agent's `hooks`, which Strands registers before any plugin, so
    an extension never owns it. Every trace line names the agent it came from."""

    def __init__(self, guard: AgentGuard, label: str, turn_cap: int | None):
        self.guard = guard
        self.label = label
        self.turn_cap = turn_cap
        self.calls = 0  # model calls in the current invocation

    def register_hooks(self, registry: Any, **kwargs: Any) -> None:
        from strands.hooks import (
            AfterInvocationEvent,
            AfterModelCallEvent,
            AfterToolCallEvent,
            BeforeInvocationEvent,
            BeforeModelCallEvent,
            BeforeToolCallEvent,
            MessageAddedEvent,
        )

        registry.add_callback(BeforeInvocationEvent, self.before_invocation)
        # First among BeforeModelCall hooks: a conversation manager may call the model from its
        # own hook (proactive summarizing), and that call is this agent's.
        registry.add_callback(BeforeModelCallEvent, self.set_label, order=-math.inf)
        # Last among BeforeModelCall hooks, so it sees what every extension hook did.
        registry.add_callback(BeforeModelCallEvent, self.before_model, order=math.inf)
        registry.add_callback(AfterModelCallEvent, self.after_model)
        registry.add_callback(BeforeToolCallEvent, lambda event: self.write(
            "tool_call", name=event.tool_use.get("name"), input=clip(event.tool_use.get("input"))))
        registry.add_callback(AfterToolCallEvent, lambda event: self.write(
            "tool_result", name=event.tool_use.get("name"), status=event.result.get("status"),
            content=clip(event.result.get("content"))))  # fmt: skip
        registry.add_callback(MessageAddedEvent, lambda event: self.write(
            "message", role=event.message.get("role"), content=clip(event.message.get("content"))))
        registry.add_callback(AfterInvocationEvent, self.after_invocation)

    def write(self, kind: str, **fields: Any) -> None:
        self.guard.trace.write(kind, agent=self.label, **fields)

    def set_label(self, event: Any) -> None:
        CURRENT_AGENT.set(self.label)

    def before_invocation(self, event: Any) -> None:
        CURRENT_AGENT.set(self.label)
        self.calls = 0
        self.write("before_invocation")

    def before_model(self, event: Any) -> None:
        CURRENT_AGENT.set(self.label)
        self.guard.check_agent(event.agent, self.label)
        self.calls += 1
        if self.turn_cap is not None and self.calls > self.turn_cap:
            event.cancel = (f"HIVE stopped agent '{self.label}': it reached the experiment's turn limit "
                            f"(max_turns={self.turn_cap}) without a final answer")  # fmt: skip
            self.write("turn_cap", max_turns=self.turn_cap)
            return
        self.write("before_model_call", model_class=type(event.agent.model).__name__,
                   model_id=event.agent.model.get_config().get("model_id"))  # fmt: skip

    def after_model(self, event: Any) -> None:
        stop = event.stop_response.stop_reason if event.stop_response else None
        self.write("after_model_call", stop_reason=stop, error=describe(event.exception) if event.exception else None)
        self.guard.check_agent(event.agent, self.label)

    def after_invocation(self, event: Any) -> None:
        self.write("after_invocation", stop_reason=getattr(event.result, "stop_reason", None))
        if self.label != self.guard.entry_label:
            self.guard.snapshot(event.agent)


def make_sandbox(pgids_file: Path) -> Any:
    from strands.sandbox.not_a_sandbox_local_environment import NotASandboxLocalEnvironment
    from strands.sandbox.posix_shell import validate_env_keys

    shell_env = {name: os.environ[name] for name in SHELL_ENV_VARIABLES if name in os.environ}

    class PgidRecordingSandbox(NotASandboxLocalEnvironment):
        """The host sandbox Strands uses by default, plus a record of every shell it starts, and an
        explicit environment for every command.

        Each command runs as `sh -c` in a new session, so the shell's pid ($$) is its process
        group; the shell appends it to child_pgids.txt before running the command. Killing the
        runner's own group never reaches these, so the controller kills each listed group.
        That shell then execs `env -i <SHELL_ENV_VARIABLES> sh -c <command>` (same pid, so
        the same group): the command sees only those variables, plus any `env` the tool passes,
        never the runner's own environment. python_repl comes through here too.
        """

        async def execute_streaming(self, command: str, *, env: dict[str, str] | None = None,
                                    **kwargs: Any) -> AsyncGenerator[Any, None]:  # fmt: skip
            validate_env_keys(env or {})
            assignments = " ".join(shlex.quote(f"{name}={value}") for name, value in {**shell_env, **(env or {})}.items())
            recorded = (f"printf '%s\\n' \"$$\" >> {shlex.quote(str(pgids_file))}; "
                        f"exec env -i {assignments} sh -c {shlex.quote(command)}")  # fmt: skip
            async for chunk in super().execute_streaming(recorded, **kwargs):
                yield chunk

    return PgidRecordingSandbox()


def vended_tools(names: list[str], descriptions: dict[str, str]) -> dict[str, Any]:
    """The SDK's vended tools by name; one with a tool_descriptions/ override is rebuilt by its
    factory (make_<name>), which reads the agent's sandbox at call time, like the default."""
    from strands import vended_tools as vended

    return {name: getattr(vended, f"make_{name}")(description=descriptions[name]) if name in descriptions
            else getattr(vended, name) for name in names}  # fmt: skip


def context_arguments(context: dict[str, Any]) -> dict[str, Any]:
    """Agent(...) keyword arguments for one normalized [valves.context] (or a role's [context])."""
    from strands.agent.conversation_manager import (
        NullConversationManager,
        SlidingWindowConversationManager,
        SummarizingConversationManager,
    )

    manager = context["manager"]
    params = {key: value for key, value in context.items() if key != "manager"}
    if isinstance(params.get("proactive_compression"), int | float) and not isinstance(params["proactive_compression"], bool):
        params["proactive_compression"] = {"compression_threshold": params["proactive_compression"]}
    if manager == "sliding_window":
        return {"conversation_manager": SlidingWindowConversationManager(**params)}
    if manager == "summarizing":
        return {"conversation_manager": SummarizingConversationManager(**params)}
    if manager == "null":
        return {"conversation_manager": NullConversationManager()}
    if manager in ("auto", "agentic"):
        return {"context_manager": manager}
    if manager == "pipeline":  # a ContextManagerConfig: preset strategy names and the stash switch
        return {"context_manager": {key: params[key] for key in ("strategies", "stash") if key in params}}
    raise RunnerError("harness_load_error", f"unknown context manager {manager!r}")


def tool_execution_arguments(tool_execution: dict[str, Any]) -> dict[str, Any]:
    """Agent(...) keyword arguments for [valves.tool_execution]. A run never returns while a
    background task still runs (wait_for_completion), and no task outlives the trial."""
    from strands.tools.executors import ConcurrentToolExecutor, SequentialToolExecutor

    executor = SequentialToolExecutor() if tool_execution["executor"] == "sequential" else ConcurrentToolExecutor()
    arguments: dict[str, Any] = {"tool_executor": executor}
    background = tool_execution.get("background")
    if background is not None:
        config = {"wait_for_completion": True, "max_concurrency": background["max_concurrency"],
                  "timeout": float(background["timeout_s"]), "always": background["always"],
                  "never": background["never"]}  # fmt: skip
        if background.get("agentic") is not None:
            config["agentic"] = background["agentic"]
        arguments["background_tasks"] = config
    return arguments


def load_skills(skill_dirs: list[str]) -> Any:
    if not skill_dirs:
        return None
    from strands import AgentSkills, Skill

    # Path-loaded skills that fail validation are only logged, even with strict=True, so load
    # each one here, where a bad SKILL.md raises.
    return AgentSkills(skills=[Skill.from_file(path, strict=True) for path in skill_dirs], strict=True)


# --- classification ---------------------------------------------------------------------------


def exception_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    pending = [error]
    while pending:
        current = pending.pop(0)
        if current is None or any(current is seen for seen in chain):
            continue
        chain.append(current)
        pending += [getattr(current, "original_exception", None), current.__cause__, current.__context__]
    return chain


def error_code(error: BaseException) -> str | None:
    code = getattr(error, "code", None)
    if isinstance(code, str):
        return code
    body = getattr(error, "body", None)
    return body.get("code") if isinstance(body, dict) and isinstance(body.get("code"), str) else None


def quota_exhausted(error: BaseException) -> bool:
    return any(error_code(item) == "insufficient_quota" for item in exception_chain(error))


def classify(error: BaseException, attribution: Attribution, guard: AgentGuard) -> tuple[str, str]:
    """(error_class, message) for an exception that ended the run, worst breach first."""
    import openai
    from strands.types.exceptions import ContextWindowOverflowException, EventLoopException, ModelThrottledException

    chain = exception_chain(error)
    root = next((item for item in reversed(chain) if not isinstance(item, EventLoopException)), error)
    if guard.problems or any(isinstance(item, ModelSwitched | BedrockDisabled) for item in chain):
        cause = next((item for item in chain if isinstance(item, ModelSwitched | BedrockDisabled)), root)
        return "model_mismatch", describe(cause)
    runner_error = next((item for item in chain if isinstance(item, RunnerError)), None)
    if runner_error is not None:
        return runner_error.error_class, str(runner_error)
    if attribution.runtime_errors:
        return "extension_error", "extension code threw during the run: " + "; ".join(attribution.runtime_errors)
    on_stack = attribution.file_on_stack(chain)
    if on_stack is not None:
        record, own_error = on_stack
        attribution.record_throw(record, "extension code", own_error)
        return "extension_error", "extension code threw during the run: " + "; ".join(attribution.runtime_errors)
    # Ahead of the provider check: the real provider chains its 400 to the overflow, but the
    # conversation outgrowing the context (the conversation_window valve, compaction) is the
    # agent's doing, not the provider failing. The scripted provider raises the same chain.
    overflows = [item for item in chain if isinstance(item, ContextWindowOverflowException)]
    if overflows:
        detail = describe(overflows[0]) + (f" (from {describe(overflows[-1])})" if len(overflows) > 1 else "")
        return "agent_error", f"the conversation no longer fits the model's context window: {detail}"
    if any(isinstance(item, ModelThrottledException | openai.RateLimitError) or getattr(item, "status_code", None) == 429
           for item in chain):  # fmt: skip
        detail = " (insufficient_quota: the account is out of credit)" if quota_exhausted(error) else ""
        return "quota", describe(root) + detail
    provider = next((item for item in chain if isinstance(item, openai.APIError)), None)
    if provider is not None:
        return "provider_error", describe(provider)
    return "agent_error", describe(root)


# --- the run ---------------------------------------------------------------------------------


@dataclass
class Outcome:
    status: str = "errored"
    final_text: str = ""
    error: str | None = None
    error_class: str | None = None


def run(spec: dict[str, Any], trace: Trace, records: list[ExtensionRecord], outcome: Outcome,
        state: dict[str, Any], stdin_text: str) -> None:  # fmt: skip
    attribution = Attribution(records, trace)
    state["attribution"] = attribution
    guard: AgentGuard = state["guard"]
    endpoint = parse_endpoint(stdin_text)
    install_guards(attribution, guard)

    from strands import Agent

    # The model is built before any candidate code runs, so a missing endpoint fails before the load phase.
    model = make_model(spec, trace, endpoint)
    del endpoint
    # From here on, every Agent built in this process gets this model and HIVE's guards.
    guard.model = model
    guard.config = json.loads(json.dumps(model.get_config(), default=str))
    guard.max_turns = spec["max_turns"]
    guard.make_retry = make_retry_factory(spec["retry"])
    guard.sandbox = make_sandbox(Path(spec["child_pgids_file"]))
    guard.entry_label = spec["entry_label"]

    # Load phase: anything failing here means the candidate did not run as written.
    for index, record in enumerate(records):
        load_extension(record, index)
        trace.write("extension_import", path=record.path, loaded=record.loaded, error=record.error)
    state["load_phase_ran"] = True
    plugins = []
    for record in records:
        for plugin in record.plugins if record.loaded else []:
            attach_window(plugin, record, attribution)
            plugins.append(plugin)
    closing = end_of_extensions_plugin()
    attach_window(closing, None, attribution)
    plugins.append(closing)

    used_tools = {*spec["tools"], *(tool for role in spec["roles"] for tool in role["tools"])}
    vended = vended_tools([name for name in spec["vended_tools"] if name in used_tools], spec["tool_descriptions"])
    try:
        skills = load_skills(spec["skills"])
        with guard.labelled(spec["entry_label"]):
            agent = Agent(
                model=model,
                system_prompt=spec["system_prompt"],
                tools=[vended[name] for name in spec["tools"] if name in vended],
                plugins=[*plugins, *([skills] if skills else [])],
                interventions=[handler for record in records if record.loaded for handler in record.handlers],
                load_tools_from_directory=False,
                **context_arguments(spec["context"]),
                **tool_execution_arguments(spec["tool_execution"]),
            )
    except BaseException as error:  # noqa: BLE001 - init_agent may raise anything, SystemExit included
        if isinstance(error, KeyboardInterrupt):
            raise
        # Building the agent runs every extension's init_agent and registers its hooks and tools,
        # and loads the skills: a failure here is the candidate's files not loading.
        refused = next((item for item in exception_chain(error) if isinstance(item, ToolRefused)), None)
        failed = attribution.current or (refused.record if refused is not None else None)
        attribution.current = None
        if failed is not None:
            failed.loaded, failed.error, failed.plugins, failed.handlers = False, describe(error), [], []
        raise RunnerError("harness_load_error", f"the agent could not be built from the candidate: {describe(error)}") from error
    attribution.current = None

    problems = [f"{record.path}: {record.error}" for record in records if not record.loaded]
    # Roles come after the entry agent, so the tools its extensions registered can be shared with them.
    extension_tools = {name: agent.tool_registry.registry[name] for record in records for name in record.tools
                       if name in agent.tool_registry.registry}  # fmt: skip
    roles = build_roles(spec["roles"], agent, vended, extension_tools, guard, attribution, problems)

    # Pi-like allowlist: an extension's tool is offered to the entry agent only if the tools valve lists it.
    allowed = set(spec["tools"])
    for name in sorted(set(extension_tools) - allowed):
        agent.tool_registry.registry.pop(name, None)
        agent.tool_registry.dynamic_tools.pop(name, None)
    active = set(agent.tool_registry.registry)
    state["active_tools"] = active
    attribution.allowed_tools = active
    attribution.agent_registry = agent.tool_registry  # from here on, any registration is refused
    manager_file = class_file(type(agent.conversation_manager))
    for record in records:
        if record.loaded and manager_file is not None and record.owns(manager_file):
            record.points.add("compaction")
    unknown = sorted(allowed - active)
    trace.write("harness", tools=sorted(active), extensions=[record.as_json(active) for record in records],
                agents={label: agent_summary(built) for label, built in {spec["entry_label"]: agent, **roles}.items()})  # fmt: skip

    if unknown:
        problems.append(f"the tools valve lists {unknown}, which no vended tool or extension provides")
    background = spec["tool_execution"].get("background") or {}
    named = {name for key in ("always", "never", "agentic") for name in background.get(key) or []} - {"*"}
    if named - active:
        problems.append(f"[valves.tool_execution.background] names {sorted(named - active)}, which are not tools "
                        "of the entry agent")  # fmt: skip
    if agent.model is not model:
        guard.problems.append(f"agent.model was replaced by {type(agent.model).__name__} while loading")
        raise RunnerError("model_mismatch", guard.problems[-1])
    if problems:
        raise RunnerError("harness_load_error", "; ".join(problems))

    # Run phase.
    try:
        result = agent(spec["instruction"], limits={"turns": spec["max_turns"]})
    finally:
        dump_messages(guard, Path(spec["messages_file"]), Path(spec["messages_dir"]))
    if guard.problems:
        raise RunnerError("model_mismatch", "; ".join(guard.problems))
    if attribution.runtime_errors:  # a throw Strands swallowed is still the candidate's code failing
        raise RunnerError("extension_error", "extension code threw during the run: " + "; ".join(attribution.runtime_errors))
    stop_reason = result.stop_reason
    trace.write("run_end", stop_reason=stop_reason)
    if stop_reason in COMPLETED_STOP_REASONS:
        outcome.status, outcome.final_text = "completed", str(result).strip()
    elif stop_reason == "limit_turns":
        outcome.error_class = "agent_error"
        outcome.error = f"the run hit its step limit (max_turns={spec['max_turns']}) before giving a final answer"
    else:
        outcome.error_class = "agent_error"
        outcome.error = f"the run ended on stop_reason {stop_reason!r}, not on a final answer"


def build_roles(roles: list[dict[str, Any]], entry: Any, vended: dict[str, Any], extension_tools: dict[str, Any],
                guard: AgentGuard, attribution: Attribution, problems: list[str]) -> dict[str, Any]:  # fmt: skip
    """Build each declarative role (agents/<role>/) and give it to the entry agent as a tool.

    A role gets its own prompt, tools (vended, or any extension's) and context; the model is
    always the experiment's, and AgentGuard gives it HIVE's hooks and a turn cap like any agent."""
    from strands import Agent

    built = {}
    for role in roles:
        name = role["name"]
        missing = [tool for tool in role["tools"] if tool not in vended and tool not in extension_tools]
        if missing:
            problems.append(f"role '{name}' lists tools {missing}, which no vended tool or extension provides")
            continue
        if name in entry.tool_registry.registry:
            owner = attribution.tool_owners.get((id(entry.tool_registry), name))
            holder = owner.path if owner is not None else "a tool of the entry agent"
            problems.append(f"role '{name}': its tool name is already taken by {holder}")
            continue
        try:
            with guard.labelled(name):
                role_agent = Agent(name=name, description=role["description"], system_prompt=role["system_prompt"],
                                   tools=[vended.get(tool) or extension_tools[tool] for tool in role["tools"]],
                                   **context_arguments(role["context"]))  # fmt: skip
            entry.tool_registry.register_tool(role_agent.as_tool(
                name=name, description=role["description"], preserve_context=role["preserve_context"],
                delegate=role["delegate"]))  # fmt: skip
        except Exception as error:  # noqa: BLE001 - a role Strands refuses is the candidate not loading as written
            problems.append(f"role '{name}' could not be built: {describe(error)}")
            continue
        built[name] = role_agent
    return built


def agent_summary(agent: Any) -> dict[str, Any]:
    """How an agent was built, for the trace's harness line."""
    return {
        "tools": sorted(agent.tool_registry.registry),
        "conversation_manager": type(agent.conversation_manager).__name__,
        "context_manager": agent.context_manager is not None,
        "tool_executor": type(agent.tool_executor).__name__,
        "background_tasks": getattr(agent, "_background_tasks", None) is not None,
    }


def class_file(cls: type) -> str | None:
    try:
        return inspect.getfile(cls)
    except (TypeError, OSError):
        return None


def dump_messages(guard: AgentGuard, messages_file: Path, messages_dir: Path) -> None:
    """The entry agent's conversation to messages.json; every other agent's to messages/<label>.json,
    as the messages after each of its invocations (an agent-as-tool resets between calls) (P6)."""
    for built in guard.agents:
        try:
            if built.label == guard.entry_label:
                messages_file.write_text(json.dumps(built.agent.messages, indent=2, default=str), encoding="utf-8")
                continue
            invocations = list(built.invocations)
            final = json.loads(json.dumps(built.agent.messages, default=str))
            if final and (not invocations or invocations[-1] != final):
                invocations.append(final)  # an invocation that never finished
            if not invocations:
                continue  # built, never run (Swarm's placeholder node, an unused role)
            messages_dir.mkdir(exist_ok=True)
            record = {"label": built.label, "parent": built.parent, "invocations": invocations}
            (messages_dir / f"{built.label}.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
        except Exception:  # evidence only; never let it mask the run's own outcome
            pass


def write_result(path: Path, outcome: Outcome, records: list[ExtensionRecord], state: dict[str, Any]) -> None:
    attribution: Attribution | None = state.get("attribution")
    active = state.get("active_tools", set())
    result: dict[str, Any] = {
        "status": outcome.status,
        "final_text": outcome.final_text,
        "error": outcome.error,
        "error_class": outcome.error_class,
    }
    if state.get("load_phase_ran"):  # absent: the run never reached the point of loading anything
        result["extensions"] = [record.as_json(active) for record in records]
    result["runtime_errors"] = list(attribution.runtime_errors) if attribution else []
    # Written to a temporary name and renamed, so a kill mid-write never leaves half a result.
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(result, indent=2), encoding="utf-8")
    partial.replace(path)


def main(argv: list[str]) -> int:
    stdin_text = read_stdin()  # first thing: before any candidate code can be imported
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    trace = Trace(Path(spec["trace_file"]))
    records = [ExtensionRecord(path=entry["path"], file=entry["file"]) for entry in spec["extensions"]]
    outcome = Outcome()
    state: dict[str, Any] = {"guard": AgentGuard(trace)}
    try:
        run(spec, trace, records, outcome, state, stdin_text)
    except BaseException as error:  # noqa: BLE001 - extension code may raise anything; the result is still written
        attribution = state.get("attribution") or Attribution(records, trace)
        state["attribution"] = attribution
        try:
            outcome.error_class, outcome.error = classify(error, attribution, state["guard"])
        except Exception as classify_error:  # a bug here must not cost the controller its result
            outcome.error_class = "agent_error"
            outcome.error = f"{describe(error)} (and classifying it failed: {describe(classify_error)})"
        trace.write("run_error", error_class=outcome.error_class, error=outcome.error,
                    traceback=clip("".join(traceback.format_exception(error)), ERROR_TEXT_LIMIT * 4))  # fmt: skip
        if isinstance(error, KeyboardInterrupt):
            write_result(Path(spec["result_file"]), outcome, records, state)
            raise
    write_result(Path(spec["result_file"]), outcome, records, state)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
