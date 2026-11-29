"""One Deep Agents trial, run inside the framework's pinned venv (.venvs/deepagents).

Started by hive/agents/deepagents/adapter.py as

    <venv python> -I runner.py <trace_dir>/run_spec.json        (cwd = the trial workdir)

with one JSON line on stdin that says how to reach the model:

- `{"endpoint": {"base_url": "...", "api_key": "<per-trial token>"}}`: the controller's model
  gateway, for every real provider. The chat model is `ChatOpenAI(base_url=..., api_key=token)`;
  the real provider key never enters this process.
- `{"credentials": {"OPENAI_API_KEY": "..."}}`: the legacy no-gateway path (empty for the
  scripted provider, which makes no network calls and ignores an endpoint).

This file imports only the stdlib and the framework, never hive: it runs in another venv,
and nothing in the controller may depend on the framework. It speaks the runner protocol of
hive/agents/runner_protocol.py through files:

- `trace.jsonl`, appended as the run goes: one `model_call` line per provider response (the
  model the provider reported, and its usage with input_tokens excluding cache reads), plus
  free-form lines (`model_request`, `tool_start`, `tool_end`, `tool_error`, ...) for the
  overseer's evidence.
- `result.json`, written once at the end, whatever happened, unless the process is killed.
- `child_pgids.txt`: the process group of every shell command, so the controller can kill
  commands the agent left running.

Checked against deepagents 0.7.28, langchain 1.4.6, langchain-core 1.6.12, langgraph 1.2.16
and langchain-openai 1.7.2. Why the less obvious choices:

- Usage is summed per model call from `on_llm_end` callbacks, not from the final state: the
  final state holds only the main agent's messages, so subagent calls would go unpaid (P12).
- The request checks, the call count and the traced usage below are a second line. With an
  endpoint, the gateway is the authority: it refuses another model or effort, enforces the call
  limit, and its ledger is what the controller bills (P3, P12). The runner's own checks still
  stop a violating request before it is sent and name the cause in the trace.
- Every request that goes through the agent's chat model is checked in `on_chat_model_start`
  (model id and reasoning effort) and counted there against `max_model_calls`, and the callback
  raises before the request is sent: an extension that overrides the model or its settings must
  not get a paid call through (P3), and every handler call inside wrap_model_call, every
  summarization call and every subagent call is a paid call. One counter per trial, held by the
  callback object (not graph state), so subagents share it. Replies are checked by the controller.
- `LocalShellBackend.execute` starts each command in a new session and waits on pipes, so a
  group kill misses it and `cmd &` blocks until its timeout. HIVE's subclass records each
  command's process group and waits on the shell itself, with output going to files.
- Every agent is a stack the runner builds the same way: the main agent, the general-purpose
  subagent (off unless the valve asks for it), each subagents/<name>.md, and the rubric grader.
  deepagents' own stacks would leave user middleware and HIVE's guards off its subagents
  (graph.py), so the runner passes each subagent spec its whole middleware list: Filesystem and
  Summarization middleware built from the valves with the experiment's one model instance (they
  replace deepagents' defaults by name), planning, a fresh instance of each extension the stack
  names (extension() is called once per stack), then HIVE's guards. The guards are a tool
  allowlist (the `tools` valve, or a subagent's own list), which also applies the candidate's tool
  descriptions, and ToolErrorMiddleware, so a tool's own exception becomes an error result while
  an extension hook's exception still ends the run. deepagents replaces any stack entry whose name
  a custom middleware reuses, in place, even entries inner to the guards; so an extension
  middleware named like a stack entry (except the summarization slot), a guard or a middleware
  the runner builds fails to load.
- Subagent specs never carry a model, so deepagents gives them the main model instance (P3), and
  the experiment's recursion_limit is bound on every compiled subagent and on the grader:
  create_agent binds 9_999, and a bound config wins over the parent's run config.
- deepagents writes evicted tool results and summarized history under the backend's artifacts
  root, which would be the graded workdir. A route sends them to <trace_dir>/artifacts instead,
  where the overseer can read them (P6).
- The token (or legacy key) never enters the environment. A process's exec-time environment
  stays readable by its children (`ps eww $PPID`, /proc/<pid>/environ) after os.environ.pop,
  so it arrives on stdin, read to EOF before anything else runs, and goes straight to the
  client constructor. Shell commands get an explicit PATH/HOME/LANG environment.
- Extension code runs in this process, so it can reach the built model object, which holds the
  token and the provider client. The request checks, the call count and the trace see only calls
  made through the langchain model; they detect mistakes and plain violations, but they are not
  a sandbox, and the static checks in validate() are not either. A call made through the client
  directly still goes to the gateway with the trial's token, so it is checked and billed there.
  On the legacy path the client holds the real key and nothing outside this process sees it.
"""

from __future__ import annotations

import sys

# First, before any import: extensions are imported in place from the candidate, which must not
# change, and `-I` ignores PYTHONDONTWRITEBYTECODE.
sys.dont_write_bytecode = True

import importlib  # noqa: E402
import importlib.util  # noqa: E402
import inspect  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

# What each AgentMiddleware hook is in the controller's neutral vocabulary (hive.contracts
# LIFECYCLE_POINTS). wrap_tool_call can both gate a call and rewrite its result.
HOOK_POINTS = {
    "before_agent": ("before_run",),
    "before_model": ("before_model_call",),
    "wrap_model_call": ("wrap_model_call",),
    "after_model": ("after_model_call",),
    "wrap_tool_call": ("before_tool_call", "after_tool_call"),
    "after_agent": ("after_run",),
}
SUMMARIZATION_SLOT = "SummarizationMiddleware"
# Names of middleware the runner builds from the valves; extensions may not take them either.
RUNNER_BUILT_NAMES = ("TodoListMiddleware", "SummarizationToolMiddleware", "RubricMiddleware")
# Every middleware name deepagents 0.7.28 puts in a stack it builds (graph.py create_deep_agent,
# main agent and subagents; some only with options HIVE never sets). A custom middleware with
# one of these names replaces that entry in place, wherever it sits, including inner to HIVE's
# guards. Only SUMMARIZATION_SLOT is open to extensions (the documented compaction slot).
DEEPAGENTS_STACK_NAMES = frozenset({
    "FilesystemMiddleware", "SubAgentMiddleware", "_ParentNotifierMiddleware", SUMMARIZATION_SLOT,
    "PatchToolCallsMiddleware", "AsyncSubAgentMiddleware", "SkillsMiddleware", "AnthropicPromptCachingMiddleware",
    "MemoryMiddleware", "HumanInTheLoopMiddleware", "UnsupportedContentMiddleware", "_ToolExclusionMiddleware",
    "_ForkTaskToolMiddleware",
})  # fmt: skip
OPENAI_CREDENTIAL = "OPENAI_API_KEY"
# Extensions are imported as modules of this package, from the candidate's extensions/ directory only.
EXTENSIONS_PACKAGE = "hive_candidate_extensions"
# Virtual paths in the agent's filesystem. Evicted results and history go under ARTIFACTS_ROOT,
# which a route maps to <trace_dir>/artifacts; skills and memory are per-trial copies.
ARTIFACTS_ROOT = "/.deepagents_artifacts"
SKILLS_ROUTE = "/skills/"
SUBAGENT_SKILLS_ROUTE = "/subagent_skills/{name}/"
MEMORY_ROUTE = "/memory/"
MEMORY_SOURCE = "/memory/AGENTS.md"
SUBAGENT_TOOL = "task"
TODO_TOOL = "write_todos"
COMPACT_TOOL = "compact_conversation"
# HIVE_TRIAL_ID is the process helper's trial marker (hive/agents/process.py): a shell command
# that daemonizes is still found and killed after the trial by it.
# The proxy variables are set only in a container (hive/sandbox), where they point at the
# deny-and-log egress proxy, so a shell command's denied request is recorded on the trial.
PROXY_ENV_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy",
                       "no_proxy")  # fmt: skip
SHELL_ENV_VARIABLES = ("PATH", "HOME", "LANG", "HIVE_TRIAL_ID", *PROXY_ENV_VARIABLES)
MAIN_AGENT_NAME = "main"
GENERAL_PURPOSE_NAME = "general-purpose"
GRADER_AGENT_NAME = "rubric_grader"  # deepagents' own name for the rubric grader agent
TRACE_TEXT_CHARS = 4000
STDERR_EXCERPT_LINES = 12


class ExtensionContractError(Exception):
    """An extension file loaded but does not follow the entry convention."""


class ModelSpecViolation(Exception):
    """A request was about to go to another model or reasoning effort than the experiment fixed."""


class ModelCallLimitReached(Exception):
    """The trial's model calls (main agent and subagents together) reached max_model_calls."""


# --- trace and result files -------------------------------------------------------------------


class TraceFile:
    def __init__(self, path: Path):
        self._file = path.open("a", encoding="utf-8")

    def write(self, kind: str, **fields: Any) -> None:
        line = {"type": kind, "t": round(time.time(), 3), **fields}
        self._file.write(json.dumps(line, default=str) + "\n")
        self._file.flush()  # a run killed on timeout still leaves every line written so far


def write_result(path: Path, result: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    os.replace(temporary, path)  # the controller never sees half a result


def clip(text: Any, limit: int = TRACE_TEXT_CHARS) -> str:
    text = text if isinstance(text, str) else str(text)
    return text if len(text) <= limit else text[:limit] + f"... [{len(text) - limit} more chars]"


# --- the run ------------------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    # First thing, before the spec or any framework or candidate code: take the token or key off stdin.
    try:
        access, access_error = read_model_access(), None
    except Exception as error:  # noqa: BLE001 (reported in result.json like any other runner failure)
        access, access_error = {"credentials": {}}, error
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    # No "extensions" key until the load phase has run: a run that failed before it has no load
    # report, and an empty one would tell the controller every extension file went missing.
    result: dict[str, Any] = {"status": "errored", "final_text": "", "error": None, "error_class": "agent_error",
                              "runtime_errors": []}  # fmt: skip
    trial = None
    try:
        if access_error is not None:
            raise access_error
        trial = Trial(spec, access)
        try:
            result.update(trial.run())
        finally:
            trial.cleanup()
    except BaseException as error:  # noqa: BLE001 (whatever happens, the controller gets a result)
        result.update(error=f"the runner failed: {type(error).__name__}: {error}", error_class="agent_error")
        if trial is not None and trial.loads is not None:
            result.setdefault("extensions", trial.loads)
        traceback.print_exc()
    write_result(Path(spec["result_file"]), result)
    return 0


def read_model_access() -> dict[str, Any]:
    """How to reach the model, as the adapter sends it: one JSON line on stdin, read to EOF.

    Exactly one of `{"endpoint": {"base_url", "api_key"}}` (the gateway) or `{"credentials":
    {"NAME": "value"}}` (legacy). stdin is then pointed at /dev/null, so nothing started later
    can read the pipe. Nothing is put in os.environ (see the module doc). An empty stdin means
    no credentials. Error messages never repeat the token.
    """
    text = sys.stdin.read() if sys.stdin is not None else ""
    devnull = os.open(os.devnull, os.O_RDONLY)
    try:
        os.dup2(devnull, 0)
    finally:
        os.close(devnull)
    if not text.strip():
        return {"credentials": {}}
    payload = json.loads(text)
    if not isinstance(payload, dict) or len(payload) != 1 or not ({"endpoint", "credentials"} & set(payload)):
        raise ValueError('stdin must hold one JSON object: {"endpoint": {"base_url": ..., "api_key": ...}} '
                         'or (legacy) {"credentials": {"NAME": "value", ...}}')  # fmt: skip
    if "endpoint" in payload:
        endpoint = payload["endpoint"]
        valid = (
            isinstance(endpoint, dict) and set(endpoint) == {"base_url", "api_key"}
            and all(isinstance(value, str) and value for value in endpoint.values())
            and endpoint["base_url"].startswith(("http://", "https://"))
        )  # fmt: skip
        if not valid:
            raise ValueError('the model endpoint on stdin must be {"base_url": "http(s)://...", "api_key": "<token>"}')
        return {"endpoint": dict(endpoint)}
    credentials = payload["credentials"]
    if not isinstance(credentials, dict) or not all(
        isinstance(name, str) and isinstance(value, str) for name, value in credentials.items()
    ):
        raise ValueError('stdin credentials must be {"NAME": "value", ...}')
    return {"credentials": dict(credentials)}


class Trial:
    def __init__(self, spec: dict[str, Any], access: dict[str, Any] | None = None):
        self.spec = spec
        self.access = access if access is not None else {"credentials": {}}
        self.loads: list[dict[str, Any]] | None = None  # set once the load phase has run
        self.workdir = Path(spec["workdir"])
        self.trace = TraceFile(Path(spec["trace_file"]))
        self.extension_files = extension_source_files(spec)  # absolute file -> candidate-relative path
        self.temporary_dirs: list[str] = []

    def cleanup(self) -> None:
        for directory in self.temporary_dirs:
            shutil.rmtree(directory, ignore_errors=True)

    def stack_names(self) -> dict[str, list[str]]:
        """Each agent (stack) the runner builds, in order, with the extensions it names."""
        spec = self.spec
        stacks = {MAIN_AGENT_NAME: list(spec["main_middleware"])}
        if spec["general_purpose"]["enabled"]:
            stacks[GENERAL_PURPOSE_NAME] = list(spec["general_purpose"]["middleware"])
        for subagent in spec["subagents"]:
            stacks[subagent["name"]] = list(subagent["middleware"])
        return stacks

    def run(self) -> dict[str, Any]:
        # Framework imports happen here, inside main()'s catch-all: a broken venv is a result too.
        fw = Framework()
        model = build_model(fw, self.spec, self.access)
        self.access.clear()  # the model holds the token or key now; this object keeps no copy

        loads, stacks = load_extensions(fw, self.spec, self.stack_names(), allowed=set(self.spec["tools"]),
                                        builtin=set(self.spec["builtin_tools"]))  # fmt: skip
        self.loads = loads
        self.trace.write("extensions_loaded", extensions=loads)
        if not all(load["loaded"] for load in loads):
            failed = [f"{load['path']}: {load['error']}" for load in loads if not load["loaded"]]
            return {"error_class": "harness_load_error", "extensions": loads,
                    "error": "extension files failed to load: " + "; ".join(failed)}  # fmt: skip

        callbacks = make_trace_callbacks(fw, self.trace, self.spec["model"], self.spec["limits"]["max_model_calls"])
        try:
            agent = self.build_agent(fw, model, stacks)
        except Exception as error:  # noqa: BLE001 (e.g. a tool deepagents rejects): the candidate can't run as written
            self.trace.write("build_error", error=f"{type(error).__name__}: {error}")
            return {"error_class": "harness_load_error", "extensions": loads,
                    "error": f"the agent could not be built from the candidate: {type(error).__name__}: {error}"}  # fmt: skip

        limits = self.spec["limits"]
        try:
            output = agent.invoke(self.agent_input(),
                                  config={"callbacks": [callbacks], "recursion_limit": limits["recursion_limit"]})  # fmt: skip
        except BaseException as error:  # noqa: BLE001 (extension code may raise SystemExit or KeyboardInterrupt)
            traceback.print_exc()
            return {"extensions": loads, **self.classify_failure(fw, error, callbacks)}
        if callbacks.violations:
            # An extension caught the violation and carried on; the run still left the experiment (P3).
            return {"extensions": loads, "error_class": "model_mismatch", "error": "; ".join(callbacks.violations)}
        if callbacks.limit_reached:
            # An extension (or the rubric grader) caught the limit error and carried on; the calls are still used up.
            return {"extensions": loads, "error_class": "agent_error", "error": self.call_limit_message()}
        return {"extensions": loads, **final_answer(fw, output)}

    def agent_input(self) -> dict[str, Any]:
        """The task, plus the skills to pin before the first model call and the rubric to grade against."""
        state: dict[str, Any] = {"messages": [{"role": "user", "content": self.spec["instruction"]}]}
        if self.spec["skills"]["pinned"]:
            state["pinned_skills"] = list(self.spec["skills"]["pinned"])
        if self.spec["rubric"] is not None:
            state["rubric"] = self.spec["rubric"]["rubric"]
        return state

    def call_limit_message(self) -> str:
        return f"the run hit the model call limit ({self.spec['limits']['max_model_calls']}) without finishing"

    def build_agent(self, fw: Framework, model: Any, stacks: dict[str, StackExtensions]) -> Any:
        spec, limits = self.spec, self.spec["limits"]
        backend, skill_sources = self.make_backend(fw)
        self.register_profile(fw, model)
        bind_subagent_recursion_limit(fw, limits["recursion_limit"])
        builder = StackBuilder(fw, spec, model, backend)
        empty = StackExtensions()
        tools_without_task = [tool for tool in spec["tools"] if tool != SUBAGENT_TOOL]

        subagents: list[dict[str, Any]] = []
        if spec["general_purpose"]["enabled"]:
            # Built explicitly, as every subagent is: deepagents' auto-added one would run without
            # HIVE's guards and the candidate's middleware. Like deepagents' own, it gets every skill.
            extensions = stacks.get(GENERAL_PURPOSE_NAME, empty)
            general = {**fw.GENERAL_PURPOSE_SUBAGENT, "tools": extensions.tools,
                       "middleware": builder.middleware(GENERAL_PURPOSE_NAME, tools_without_task, extensions,
                                                        skill_sources.get(GENERAL_PURPOSE_NAME))}  # fmt: skip
            if spec["general_purpose"]["description"]:
                general["description"] = spec["general_purpose"]["description"]
            if spec["prompts"].get("general_purpose"):
                general["system_prompt"] = spec["prompts"]["general_purpose"]
            subagents.append(general)
        for subagent in spec["subagents"]:
            name, extensions = subagent["name"], stacks.get(subagent["name"], empty)
            declared = {"name": name, "description": subagent["description"], "system_prompt": subagent["system_prompt"],
                        "tools": extensions.tools,
                        "middleware": builder.middleware(name, subagent["tools"], extensions, skill_sources.get(name))}  # fmt: skip
            if subagent["mode"] == "fork":
                declared["mode"] = "fork"
            if subagent["response_schema"] is not None:
                # The schema's title names the structured-output tool (ToolStrategy) or response format.
                declared["response_format"] = {"title": f"{name.replace('-', '_')}_response", **subagent["response_schema"]}
            subagents.append(declared)

        extensions = stacks.get(MAIN_AGENT_NAME, empty)
        prompt_parts = [part for part in (spec.get("system_prompt"), spec["workdir_note"]) if part and part.strip()]
        return fw.create_deep_agent(
            model,
            tools=extensions.tools,
            system_prompt="\n\n".join(part.strip() for part in prompt_parts),
            middleware=builder.middleware(MAIN_AGENT_NAME, spec["tools"], extensions, skill_sources.get(MAIN_AGENT_NAME),
                                          main=True),  # fmt: skip
            subagents=subagents,
            skills=skill_sources.get(MAIN_AGENT_NAME),
            memory=[MEMORY_SOURCE] if spec["memory_dir"] else None,
            backend=backend,
            name=MAIN_AGENT_NAME,
        )

    def register_profile(self, fw: Framework, model: Any) -> None:
        """The harness profile for this model, from candidate data only (candidate code may not touch it).

        It switches off the auto-added general-purpose subagent (the runner builds it), and carries
        what deepagents applies only through a profile: the prompt suffix every stack gets, the
        `task` tool's description, and switching summarization off.
        """
        spec = self.spec
        task_description = spec["tool_descriptions"].get(SUBAGENT_TOOL)
        excluded = frozenset() if spec["summarization"]["enabled"] else frozenset({SUMMARIZATION_SLOT})
        key = f"{fw.get_model_provider(model)}:{fw.get_model_identifier(model)}"
        fw.register_harness_profile(key, fw.HarnessProfile(
            general_purpose_subagent=fw.GeneralPurposeSubagentProfile(enabled=False),
            system_prompt_suffix=spec["prompt_suffix"],
            tool_description_overrides={SUBAGENT_TOOL: task_description} if task_description else {},
            excluded_middleware=excluded,
        ))  # fmt: skip

    def make_backend(self, fw: Framework) -> tuple[Any, dict[str, list[str]]]:
        """The shell backend at the workdir, with routes for the copies and the artifacts.

        Returns the backend and each stack's skill sources. Copies, because the agent can write
        under every route and must not change the candidate.
        """
        spec, limits = self.spec, self.spec["limits"]
        shell = make_shell_backend(fw, self.workdir, Path(spec["child_pgids_file"]), limits["shell_timeout_s"],
                                   spec["filesystem"]["max_output_bytes"])  # fmt: skip
        artifacts = Path(spec["artifacts_dir"])
        artifacts.mkdir(parents=True, exist_ok=True)
        routes = {ARTIFACTS_ROOT + "/": fw.FilesystemBackend(root_dir=artifacts, virtual_mode=True)}
        sources: dict[str, list[str]] = {}
        if spec.get("skills_dir"):
            routes[SKILLS_ROUTE] = fw.FilesystemBackend(root_dir=self.copy_of(spec["skills_dir"]), virtual_mode=True)
            sources[MAIN_AGENT_NAME] = [SKILLS_ROUTE]
            sources[GENERAL_PURPOSE_NAME] = [SKILLS_ROUTE]
        for subagent in spec["subagents"]:
            if subagent["skills"]:
                route = SUBAGENT_SKILLS_ROUTE.format(name=subagent["name"])
                copy = self.copy_of(spec["skills_dir"], only=subagent["skills"])
                routes[route] = fw.FilesystemBackend(root_dir=copy, virtual_mode=True)
                sources[subagent["name"]] = [route]
        if spec["memory_dir"]:
            routes[MEMORY_ROUTE] = fw.FilesystemBackend(root_dir=self.copy_of(spec["memory_dir"]), virtual_mode=True)
        return fw.CompositeBackend(default=shell, routes=routes, artifacts_root=ARTIFACTS_ROOT), sources

    def copy_of(self, directory: str, only: list[str] | None = None) -> str:
        copy = tempfile.mkdtemp(prefix="hive-candidate-copy-")
        self.temporary_dirs.append(copy)
        for name in only if only is not None else [""]:
            shutil.copytree(Path(directory) / name, Path(copy) / name, dirs_exist_ok=True)
        return copy

    def classify_failure(self, fw: Framework, error: BaseException, callbacks: Any) -> dict[str, Any]:
        described = f"{type(error).__name__}: {error}"
        self.trace.write("run_error", error=clip(described))
        if isinstance(error, ModelSpecViolation) or callbacks.violations:
            return {"error_class": "model_mismatch", "error": "; ".join(callbacks.violations) or described}
        if isinstance(error, ModelCallLimitReached) or callbacks.limit_reached:
            return {"error_class": "agent_error", "error": self.call_limit_message()}
        if fw.is_quota_error(error):
            return {"error_class": "quota", "error": f"the provider refused for rate limit or quota: {described}"}
        if fw.is_provider_error(error):
            return {"error_class": "provider_error", "error": f"the model provider failed: {described}"}
        if isinstance(error, fw.GraphRecursionError):
            limit = self.spec["limits"]["recursion_limit"]
            return {"error_class": "agent_error",
                    "error": f"the run hit the step limit (recursion limit: {limit} graph steps) without finishing"}  # fmt: skip
        if isinstance(error, fw.ModelCallLimitExceededError):
            # Only an extension's own ModelCallLimitMiddleware raises this; HIVE's limit is ModelCallLimitReached.
            return {"error_class": "agent_error", "error": f"an extension's model call limit ended the run: {described}"}
        origin = self.extension_frame(error)
        if origin is not None:
            return {"error_class": "extension_error", "runtime_errors": [f"{origin}: {described}"],
                    "error": f"extension code threw during the run: {origin}: {described}"}  # fmt: skip
        return {"error_class": "agent_error", "error": f"the run crashed: {clip(described, 1000)}"}

    def extension_frame(self, error: BaseException) -> str | None:
        """'extensions/x.py:LINE in FUNC' for the innermost frame of extension code, if any."""
        seen: set[int] = set()
        current: BaseException | None = error
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            for frame in reversed(traceback.extract_tb(current.__traceback__)):
                path = self.extension_files.get(os.path.realpath(frame.filename))
                if path is not None:
                    return f"{path}:{frame.lineno} in {frame.name}"
            current = current.__cause__ or current.__context__
        return None


def extension_source_files(spec: dict[str, Any]) -> dict[str, str]:
    """Every Python file under the candidate's extensions/, by real path -> candidate-relative path."""
    directory = spec.get("extensions_dir")
    if not directory or not Path(directory).is_dir():
        return {}
    root = Path(directory)
    return {os.path.realpath(path): f"extensions/{path.relative_to(root).as_posix()}" for path in root.rglob("*.py")}


class StackBuilder:
    """The middleware list of one agent: what the valves configure, the stack's extensions, the guards.

    Order (deepagents swaps same-named entries into their place in its own stack, and appends the
    rest after its core, ahead of skills, prompt caching and memory): Filesystem, Summarization
    (both replace deepagents' defaults in place), the compact tool, planning, the rubric (main
    agent only), the extensions in the order the stack names them, HIVE's guards, then Skills and
    Memory (replacing deepagents' tail entries in place).
    """

    def __init__(self, fw: Framework, spec: dict[str, Any], model: Any, backend: Any):
        self.fw, self.spec, self.model, self.backend = fw, spec, model, backend
        self.prompts: dict[str, str] = spec["prompts"]
        self.descriptions: dict[str, str] = spec["tool_descriptions"]

    def middleware(self, stack: str, allowed: list[str], extensions: StackExtensions, skill_sources: list[str] | None,
                   *, main: bool = False) -> list:  # fmt: skip
        fw, spec = self.fw, self.spec
        items: list = [self.filesystem()]
        summarization = None
        slot_taken = any(item.name == SUMMARIZATION_SLOT for item in extensions.middleware)
        if slot_taken and not spec["summarization"]["enabled"]:
            # The profile's exclusion removes every entry with that name, the extension's too.
            raise ValueError(f"an extension in the '{stack}' stack takes the '{SUMMARIZATION_SLOT}' slot, but "
                             "[valves.summarization] enabled = false removes that slot")  # fmt: skip
        if spec["summarization"]["enabled"] and not slot_taken:
            summarization = self.summarization()
            items.append(summarization)
        if spec["summarization"]["compact_tool"] and COMPACT_TOOL in allowed:
            if summarization is None:
                raise ValueError(f"[valves.summarization] compact_tool needs deepagents' summarization in the '{stack}' "
                                 f"stack, but an extension takes its '{SUMMARIZATION_SLOT}' slot there")  # fmt: skip
            items.append(fw.SummarizationToolMiddleware(summarization))
        if spec["planning"]["todo_list"] and TODO_TOOL in allowed:
            items.append(fw.TodoListMiddleware(**self.planning_options()))
        if main and spec["rubric"] is not None:
            items.append(self.rubric())
        items += extensions.middleware
        items += hive_guards(fw, allowed, self.descriptions)
        if skill_sources:
            gated = [describe_tool(tool, self.descriptions.get(tool.name)) for tool in extensions.gated_tools]
            options = {"system_prompt": self.prompts["skills"]} if "skills" in self.prompts else {}
            items.append(fw.SkillsMiddleware(backend=self.backend, sources=skill_sources, tools=gated or None, **options))
        if main and spec["memory_dir"]:
            options = {"system_prompt": self.prompts["memory"]} if "memory" in self.prompts else {}
            items.append(fw.MemoryMiddleware(backend=self.backend, sources=[MEMORY_SOURCE], add_cache_control=True,
                                             **options))  # fmt: skip
        return items

    def filesystem(self) -> Any:
        options = dict(self.spec["filesystem"])
        options.pop("max_output_bytes")  # the shell backend's, set in make_backend
        if "filesystem" in self.prompts:
            options["system_prompt"] = self.prompts["filesystem"]
        return self.fw.FilesystemMiddleware(backend=self.backend, max_execute_timeout=self.spec["limits"]["max_execute_timeout"],
                                            **options)  # fmt: skip

    def summarization(self) -> Any:
        """deepagents' summarizer, as create_summarization_middleware builds it, with the valves on top."""
        config = self.spec["summarization"]
        defaults = self.fw.compute_summarization_defaults(self.model)
        trigger = config["trigger"]
        if trigger is not None:
            trigger = tuple(trigger) if isinstance(trigger[0], str) else [tuple(size) for size in trigger]
        truncate = dict(defaults["truncate_args_settings"])
        for key, value in (config["truncate_args"] or {}).items():
            truncate[key] = tuple(value) if isinstance(value, list) else value
        options = {"summary_prompt": self.prompts["summary"]} if "summary" in self.prompts else {}
        return self.fw.SummarizationMiddleware(
            self.model,
            backend=self.backend,
            trigger=trigger if trigger is not None else defaults["trigger"],
            keep=tuple(config["keep"]) if config["keep"] is not None else defaults["keep"],
            trim_tokens_to_summarize=config["trim_tokens_to_summarize"],
            truncate_args_settings=truncate,
            **options,
        )

    def planning_options(self) -> dict[str, str]:
        options = {"system_prompt": self.prompts["planning"]} if "planning" in self.prompts else {}
        if TODO_TOOL in self.descriptions:
            options["tool_description"] = self.descriptions[TODO_TOOL]
        return options

    def rubric(self) -> Any:
        config = self.spec["rubric"]
        options = {"system_prompt": config["grader_prompt"]} if config["grader_prompt"] else {}
        return hive_middleware_classes(self.fw)["HiveRubric"](
            model=self.model,  # the experiment's instance: the grader is the same model (P3)
            max_iterations=config["max_iterations"],
            grader_middleware=hive_guards(self.fw, [], {}),  # the grader gets no tools
            recursion_limit=self.spec["limits"]["recursion_limit"],
            **options,
        )


def final_answer(fw: Framework, output: Any) -> dict[str, Any]:
    """Completed only on the framework's own end-of-run signal: a model reply with no tool calls."""
    messages = output.get("messages") if isinstance(output, dict) else None
    last = messages[-1] if messages else None
    if isinstance(last, fw.AIMessage) and not last.tool_calls:
        return {"status": "completed", "final_text": last.text, "error": None, "error_class": None}
    kind = type(last).__name__ if last is not None else "nothing"
    detail = " with tool calls still pending" if isinstance(last, fw.AIMessage) else ""
    return {"error_class": "agent_error", "error": f"the run ended on {kind}{detail}, not on a final model reply"}


# --- the framework, imported lazily ---------------------------------------------------------------


class Framework:
    """The framework names this runner uses, imported once, inside main()'s error handling."""

    def __init__(self) -> None:
        from deepagents import (
            GeneralPurposeSubagentProfile,
            HarnessProfile,
            create_deep_agent,
            register_harness_profile,
        )
        from deepagents._models import get_model_identifier, get_model_provider
        from deepagents.backends import CompositeBackend, FilesystemBackend, LocalShellBackend
        from deepagents.backends.protocol import ExecuteResponse
        from deepagents.middleware import subagents as subagents_module
        from deepagents.middleware.filesystem import FilesystemMiddleware
        from deepagents.middleware.memory import MemoryMiddleware
        from deepagents.middleware.rubric import RubricMiddleware
        from deepagents.middleware.skills import SkillsMiddleware
        from deepagents.middleware.subagents import GENERAL_PURPOSE_SUBAGENT
        from deepagents.middleware.summarization import (
            SummarizationMiddleware,
            SummarizationToolMiddleware,
            compute_summarization_defaults,
        )
        from langchain.agents.middleware import (
            AgentMiddleware,
            ContextEditingMiddleware,
            TodoListMiddleware,
            ToolErrorMiddleware,
        )
        from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
        from langchain_core.callbacks import BaseCallbackHandler
        from langchain_core.exceptions import ModelAPIError, ModelError, ModelRateLimitError
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage, ToolMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        from langchain_core.tools import BaseTool, tool
        from langgraph.errors import GraphRecursionError

        self.GeneralPurposeSubagentProfile = GeneralPurposeSubagentProfile
        self.HarnessProfile = HarnessProfile
        self.create_deep_agent = create_deep_agent
        self.register_harness_profile = register_harness_profile
        self.get_model_identifier = get_model_identifier
        self.get_model_provider = get_model_provider
        self.CompositeBackend = CompositeBackend
        self.FilesystemBackend = FilesystemBackend
        self.LocalShellBackend = LocalShellBackend
        self.ExecuteResponse = ExecuteResponse
        self.GENERAL_PURPOSE_SUBAGENT = GENERAL_PURPOSE_SUBAGENT
        self.subagents_module = subagents_module
        self.FilesystemMiddleware = FilesystemMiddleware
        self.MemoryMiddleware = MemoryMiddleware
        self.RubricMiddleware = RubricMiddleware
        self.SkillsMiddleware = SkillsMiddleware
        self.SummarizationMiddleware = SummarizationMiddleware
        self.SummarizationToolMiddleware = SummarizationToolMiddleware
        self.compute_summarization_defaults = compute_summarization_defaults
        self.TodoListMiddleware = TodoListMiddleware
        self.tool = tool
        self.AgentMiddleware = AgentMiddleware
        self.ContextEditingMiddleware = ContextEditingMiddleware
        self.ToolErrorMiddleware = ToolErrorMiddleware
        self.ModelCallLimitExceededError = ModelCallLimitExceededError
        self.BaseCallbackHandler = BaseCallbackHandler
        self.ModelAPIError = ModelAPIError
        self.ModelError = ModelError
        self.ModelRateLimitError = ModelRateLimitError
        self.BaseChatModel = BaseChatModel
        self.AIMessage = AIMessage
        self.ToolMessage = ToolMessage
        self.ChatGeneration = ChatGeneration
        self.ChatResult = ChatResult
        self.BaseTool = BaseTool
        self.GraphRecursionError = GraphRecursionError

    def is_quota_error(self, error: BaseException) -> bool:
        if isinstance(error, self.ModelRateLimitError) or getattr(error, "status_code", None) == 429:
            return True
        text = f"{getattr(error, 'code', '')} {error}".lower()
        return isinstance(error, self.ModelError) and ("insufficient_quota" in text or "billing" in text)

    def is_provider_error(self, error: BaseException) -> bool:
        if isinstance(error, self.ModelError):
            return True
        try:
            import openai
        except ImportError:
            return False
        return isinstance(error, openai.OpenAIError)


def build_model(fw: Framework, spec: dict[str, Any], access: dict[str, Any]) -> Any:
    model = spec["model"]
    if model["provider"] == "openai":
        from langchain_openai import ChatOpenAI

        endpoint = access.get("endpoint")
        if endpoint is not None:
            # The gateway: its base_url and the per-trial token. Explicit, so OPENAI_BASE_URL could
            # not redirect the client even if it were in the environment.
            server = {"base_url": endpoint["base_url"], "api_key": endpoint["api_key"]}
        else:
            # Legacy, no gateway: the real key, on the SDK's default base URL.
            key = (access.get("credentials") or {}).get(OPENAI_CREDENTIAL)
            if not key:
                raise ValueError(f"neither a model endpoint nor {OPENAI_CREDENTIAL} arrived on stdin for model "
                                 "provider 'openai'")  # fmt: skip
            server = {"api_key": key}
        limits = spec["limits"]
        return ChatOpenAI(
            model=model["id"],
            **server,  # explicit: neither the token nor the key is ever in os.environ for the client to find
            use_responses_api=True,
            reasoning={"effort": model["reasoning_effort"]},
            timeout=limits["provider_timeout_s"],
            max_retries=limits["max_retries"],
        )
    if model["provider"] == "scripted":
        turns = json.loads(Path(spec["scripted_turns_file"]).read_text(encoding="utf-8"))
        return scripted_model_class(fw)(model_name=model["id"], reasoning={"effort": model["reasoning_effort"]},
                                        turns=turns)  # fmt: skip
    raise ValueError(f"unsupported model provider {model['provider']!r}")


def scripted_model_class(fw: Framework) -> type:
    """A test-only chat model that replays scripted turns (provider "scripted").

    The stock langchain fakes can't bind tools, and deep agents always bind them. Each turn is
    {"text", "tool_calls": [{"name", "args"}], "usage": {"input", "output", "cache_read"},
    "model"} or {"raise": "rate_limit" | "insufficient_quota" | "provider" | "runtime",
    "message"}; the last turn repeats once the script runs out. Like ChatOpenAI, `input`
    counts cache reads too, it reports `model_name` in response_metadata, and bound tools
    and settings show up in the callbacks' invocation_params.
    """

    class ScriptedChatModel(fw.BaseChatModel):
        model_name: str
        reasoning: dict
        turns: list
        position: int = 0

        @property
        def _llm_type(self) -> str:
            return "hive-scripted"

        @property
        def _identifying_params(self) -> dict[str, Any]:
            return {"model_name": self.model_name, "reasoning": self.reasoning}

        def _get_ls_params(self, stop: Any = None, **kwargs: Any) -> Any:
            params = super()._get_ls_params(stop=stop, **kwargs)
            params["ls_provider"] = "scripted"
            return params

        def bind_tools(self, tools: Any, *, tool_choice: Any = None, **kwargs: Any) -> Any:
            bound = [{"type": "function", "name": tool_name(tool), "description": tool_description(tool)} for tool in tools]
            return self.bind(tools=bound, **kwargs)

        def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
            turn = self.turns[min(self.position, len(self.turns) - 1)]
            self.position += 1
            if "raise" in turn:
                raise scripted_error(fw, turn["raise"], turn.get("message", "scripted failure"))
            calls = [
                {"name": call["name"], "args": call.get("args", {}), "id": call.get("id") or f"call_{self.position}_{index}",
                 "type": "tool_call"}
                for index, call in enumerate(turn.get("tool_calls", []))
            ]  # fmt: skip
            usage = turn.get("usage", {})
            cache_read = usage.get("cache_read", 0)
            input_tokens, output_tokens = usage.get("input", 0), usage.get("output", 0)
            message = fw.AIMessage(
                content=turn.get("text", ""),
                tool_calls=calls,
                usage_metadata={"input_tokens": input_tokens, "output_tokens": output_tokens,
                                "total_tokens": input_tokens + output_tokens,
                                "input_token_details": {"cache_read": cache_read}},
                response_metadata={"model_name": turn.get("model", self.model_name), "model_provider": "scripted",
                                   "finish_reason": "tool_calls" if calls else "stop"},
            )  # fmt: skip
            return fw.ChatResult(generations=[fw.ChatGeneration(message=message)])

    return ScriptedChatModel


def scripted_error(fw: Framework, kind: str, message: str) -> Exception:
    if kind == "rate_limit":
        return fw.ModelRateLimitError(message)
    if kind == "insufficient_quota":
        error = fw.ModelRateLimitError(f"Error code: 429 - insufficient_quota: {message}")
        error.code = "insufficient_quota"
        return error
    if kind == "provider":
        return fw.ModelAPIError(message)
    return RuntimeError(message)


def tool_name(tool: Any) -> str:
    if isinstance(tool, dict):
        return str(tool.get("name") or tool.get("function", {}).get("name") or "")
    return str(getattr(tool, "name", "") or getattr(tool, "__name__", ""))


def tool_description(tool: Any) -> str:
    """What the model is told a tool does: a BaseTool's description, or a provider dict's."""
    if isinstance(tool, dict):
        return str(tool.get("description") or tool.get("function", {}).get("description") or "")
    return str(getattr(tool, "description", "") or "")


def describe_tool(tool: Any, description: str | None) -> Any:
    """`tool` with the candidate's description (tool_descriptions/<tool>.md), or unchanged."""
    if not description or tool_description(tool) == description:
        return tool
    if isinstance(tool, dict):
        if isinstance(tool.get("function"), dict):
            return {**tool, "function": {**tool["function"], "description": description}}
        return {**tool, "description": description}
    return tool.model_copy(update={"description": description})


# --- extensions -------------------------------------------------------------------------------------


class StackExtensions:
    """What the extensions one stack names returned, from that stack's own extension() calls."""

    def __init__(self) -> None:
        self.middleware: list = []
        self.tools: list = []  # given to the agent
        self.gated_tools: list = []  # given to SkillsMiddleware: shown once a skill that lists them is read
        self.owners: dict[str, str] = {}  # middleware name -> the extension that returned it


def load_extensions(fw: Framework, spec: dict[str, Any], stacks: dict[str, list[str]], *, allowed: set[str],
                    builtin: set[str]) -> tuple[list[dict[str, Any]], dict[str, StackExtensions]]:  # fmt: skip
    """Import every extension, then call its extension() once per stack that names it; report each one.

    `stacks` maps each agent to the extension names it runs, in order. An extension no stack names
    is still called once, so the contract is checked for every file the controller expects to
    load. `allowed` is the tools valve; `builtin` the framework's own tool names, which an
    extension tool must not reuse (two tools with one name would leave which one runs to the
    framework). A failure anywhere marks that extension not loaded.
    """
    if spec["extensions"]:
        install_extension_importer(spec["extensions_dir"])
    gated = set(spec["skills"]["gated_tools"])
    built: dict[str, StackExtensions] = {stack: StackExtensions() for stack in stacks}
    loads = []
    for entry in spec["extensions"]:
        load: dict[str, Any] = {"path": entry["path"], "loaded": False, "error": None, "registered": [], "stacks": []}
        try:
            module = import_extension(entry["name"])
            users = [stack for stack, names in stacks.items() if entry["name"] in names]
            registered: list[str] = []
            for stack in users or [None]:
                items = [as_tool_or_middleware(fw, item) for item in call_entry_function(module)]
                for item in items:
                    registered += registration_of(fw, item, allowed, builtin)
                if stack is None:
                    continue
                target = built[stack]
                file_middleware = [item for item in items if isinstance(item, fw.AgentMiddleware)]
                target.owners.update(check_middleware_names(file_middleware, entry["path"], target.owners))
                target.middleware += file_middleware
                for item in items:
                    if isinstance(item, fw.BaseTool):
                        (target.gated_tools if item.name in gated else target.tools).append(item)
            load.update(loaded=True, registered=list(dict.fromkeys(registered)), stacks=users)
        except BaseException as error:  # noqa: BLE001 (an extension may raise anything, KeyboardInterrupt included)
            load["error"] = describe_load_error(error, entry)
        loads.append(load)
    return loads, built


def install_extension_importer(directory: str) -> None:
    """Make `hive_candidate_extensions.<name>` import `<directory>/<name>.py` or `<name>/__init__.py`.

    The candidate directory never goes on sys.path, so a candidate module named like a stdlib or
    framework module (`json.py`) can't shadow it, and packages import their own modules
    relatively. Only `.py` source is ever loaded, compiled from the file itself: no bytecode
    cache, compiled module or file validate() didn't parse. Every package has an empty __path__,
    so no other finder looks inside the candidate.
    """
    import importlib.abc
    import importlib.machinery

    root = Path(directory)

    class SourceOnlyLoader(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname: str) -> Any:
            path = self.get_filename(fullname)
            return self.source_to_code(self.get_data(path), path)

    class CandidateExtensionFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
            if fullname == EXTENSIONS_PACKAGE:
                return importlib.machinery.ModuleSpec(fullname, None, is_package=True)
            if not fullname.startswith(EXTENSIONS_PACKAGE + "."):
                return None
            base = root.joinpath(*fullname.split(".")[1:])
            for file, package in ((base / "__init__.py", True), (base.with_name(base.name + ".py"), False)):
                if file.is_file():
                    return importlib.util.spec_from_file_location(
                        fullname, file, loader=SourceOnlyLoader(fullname, str(file)),
                        submodule_search_locations=[] if package else None,
                    )  # fmt: skip
            return None

    if not any(type(finder).__name__ == "CandidateExtensionFinder" for finder in sys.meta_path):
        sys.meta_path.insert(0, CandidateExtensionFinder())


def import_extension(name: str) -> Any:
    module_name = f"{EXTENSIONS_PACKAGE}.{name}"
    try:
        return importlib.import_module(module_name)
    except BaseException:
        # A half-imported module (or its helpers) must not linger for another extension to pick up.
        for loaded in [key for key in sys.modules if key == module_name or key.startswith(module_name + ".")]:
            del sys.modules[loaded]
        raise


def as_tool_or_middleware(fw: Framework, item: Any) -> Any:
    """One item extension() returned: middleware and tools as they are, a plain function as a tool."""
    if isinstance(item, fw.BaseTool | fw.AgentMiddleware):
        return item
    if isinstance(item, dict):
        raise ExtensionContractError(
            "extension() returned a dict tool; provider-hosted tools run and bill outside the trial's token usage "
            "(P12), so return a BaseTool or a plain function instead"
        )
    if inspect.isfunction(item):
        return fw.tool(item)  # as create_agent does with a callable; it needs a docstring
    raise ExtensionContractError(
        f"extension() returned a {type(item).__name__}; each item must be an AgentMiddleware, a BaseTool or a "
        "plain function (made into a tool)"
    )


def check_middleware_names(items: list, path: str, owners: dict[str, str]) -> dict[str, str]:
    """Reject a middleware name deepagents or HIVE would swap into its stack in place, or one already taken.

    deepagents replaces a same-named stack entry instead of adding the middleware, even entries
    inner to HIVE's guards, and keeps only the last of two custom middleware sharing a stack
    name. `owners` holds the names this stack already has. Returns the names this file adds.
    """
    reserved = (DEEPAGENTS_STACK_NAMES - {SUMMARIZATION_SLOT}) | HIVE_MIDDLEWARE_NAMES
    names: dict[str, str] = {}
    for item in items:
        name = item.name
        if name in reserved:
            raise ExtensionContractError(
                f"it returns middleware named '{name}', a name deepagents or HIVE uses in the agent's middleware "
                f"stack; rename it (the only stack name an extension may take is '{SUMMARIZATION_SLOT}')"
            )
        owner = names.get(name) or owners.get(name)
        if owner is not None:
            raise ExtensionContractError(f"it returns middleware named '{name}', a duplicate of one from {owner}")
        names[name] = path
    return names


def call_entry_function(module: Any) -> list:
    entry = getattr(module, "extension", None)
    if not callable(entry):
        raise ExtensionContractError("the file defines no `extension()` function")
    items = entry()
    if not isinstance(items, list | tuple):
        raise ExtensionContractError(f"extension() returned {type(items).__name__}, not a list")
    return list(items)


def registration_of(fw: Framework, item: Any, allowed: set[str], builtin: set[str]) -> list[str]:
    """What one returned object hooks, as neutral lifecycle ids and 'tool:<name>' entries."""
    if isinstance(item, fw.BaseTool):
        return tool_registration(item, allowed, builtin)
    registered: list[str] = []
    cls = type(item)
    for hook, points in HOOK_POINTS.items():
        # The same override test create_agent uses (langchain/agents/factory.py).
        sync_hook = getattr(cls, hook) is not getattr(fw.AgentMiddleware, hook)
        async_hook = getattr(cls, "a" + hook) is not getattr(fw.AgentMiddleware, "a" + hook)
        if async_hook and not sync_hook:
            raise ExtensionContractError(
                f"{item.name} defines only `a{hook}`; the runner invokes the agent synchronously, so define `{hook}`"
            )
        if sync_hook:
            registered += points
    if item.name == SUMMARIZATION_SLOT or isinstance(item, fw.ContextEditingMiddleware):
        registered.append("compaction")
    for tool in getattr(item, "tools", None) or ():
        registered += tool_registration(tool, allowed, builtin)
    return registered


def tool_registration(tool: Any, allowed: set[str], builtin: set[str]) -> list[str]:
    name = tool_name(tool)
    if name in builtin:
        raise ExtensionContractError(f"it registers a tool named '{name}', which is a built-in tool's name")
    if name not in allowed:
        raise ExtensionContractError(
            f"it registers the tool '{name}', which the [valves] tools list does not include; "
            "list it there or the model can never call it"
        )
    return ["register_tool", f"tool:{name}"]


def describe_load_error(error: BaseException, entry: dict[str, str]) -> str:
    """The error, with the innermost line of this extension's own code it came from."""
    described = f"{type(error).__name__}: {error}"
    if isinstance(error, ExtensionContractError):
        return described
    entry_file = os.path.realpath(entry["file"])
    own = [frame for frame in traceback.extract_tb(error.__traceback__) if _is_own_file(frame.filename, entry)]
    if not own:
        return described
    file, line = os.path.realpath(own[-1].filename), own[-1].lineno
    if file == entry_file:
        return f"{described} (line {line})"
    helper = Path(file).relative_to(Path(entry_file).parent).as_posix()  # a module of the package
    return f"{described} ({entry['path']}/{helper} line {line})"


def _is_own_file(filename: str, entry: dict[str, str]) -> bool:
    file, entry_file = os.path.realpath(filename), os.path.realpath(entry["file"])
    if not entry["path"].endswith(".py"):  # a package: any file under its directory
        return file.startswith(os.path.dirname(entry_file) + os.sep)
    return file == entry_file


# --- HIVE's guards ----------------------------------------------------------------------------------


def hive_guards(fw: Framework, allowed_tools: list[str], descriptions: dict[str, str]) -> list:
    """Inner to every extension middleware (load_extensions rejects names deepagents would swap
    in place), so an extension's hooks see the allowlisted tools and its exceptions are not
    turned into tool results. The model-call limit is not here: it is counted per trial in the
    trace callback, which sees every call, retries, subagents and the grader included.

    `descriptions` are the candidate's tool descriptions, applied here because this is the one
    place every tool of a stack passes through, whoever registered it (deepagents, a runner-built
    middleware or an extension). `task` is the exception: its description is a template the
    harness profile fills in.
    """
    classes = hive_middleware_classes(fw)
    return [
        classes["HiveToolAllowlist"](allowed_tools, {name: text for name, text in descriptions.items()
                                                     if name != SUBAGENT_TOOL}),  # fmt: skip
        classes["HiveToolErrors"](on_error=lambda error, request: tool_error_content(fw, error)),
    ]


def bind_subagent_recursion_limit(fw: Framework, recursion_limit: int) -> None:
    """Bind the experiment's step limit on every subagent deepagents compiles.

    create_agent binds recursion_limit=9_999 on each compiled agent, and a subagent's bound
    config wins over the parent's run config (deepagents subagents.py, `task`), so the limit
    passed to invoke never reaches it. deepagents compiles declarative subagents through the
    module-level create_sub_agent, so HIVE wraps that once for this process (one trial).
    """
    module = fw.subagents_module
    original = module.create_sub_agent
    if getattr(original, "hive_recursion_limit", None) == recursion_limit:
        return

    def create_sub_agent(*args: Any, **kwargs: Any) -> Any:
        return original(*args, **kwargs).with_config(recursion_limit=recursion_limit)

    create_sub_agent.hive_recursion_limit = recursion_limit
    module.create_sub_agent = create_sub_agent


def tool_error_content(fw: Framework, error: Exception) -> str | None:
    # None lets the exception through: provider failures, limits and model checks from inside
    # a subagent's `task` call must end the run with their own class, not become tool output.
    passthrough = (ModelSpecViolation, ModelCallLimitReached, fw.ModelError, fw.ModelCallLimitExceededError,
                   fw.GraphRecursionError)  # fmt: skip
    if isinstance(error, passthrough) or fw.is_provider_error(error):
        return None
    return f"Error: {type(error).__name__}: {error}"


_GUARD_CLASSES: dict[str, type] = {}
_GUARD_NAMES = ("HiveToolAllowlist", "HiveToolErrors")  # the guards' middleware names (their class names)
# Every middleware name the runner itself puts in a stack: an extension may take none of them.
HIVE_MIDDLEWARE_NAMES = frozenset({*_GUARD_NAMES, *RUNNER_BUILT_NAMES})


def hive_middleware_classes(fw: Framework) -> dict[str, type]:
    if _GUARD_CLASSES:
        return _GUARD_CLASSES

    class HiveToolErrors(fw.ToolErrorMiddleware):
        """A tool's own exception becomes an error result the model sees, as in Pi."""

    class HiveToolAllowlist(fw.AgentMiddleware):
        """The `tools` valve: unlisted tools are hidden from the model and refused if called anyway."""

        def __init__(self, allowed: list[str], descriptions: dict[str, str]):
            self.allowed = frozenset(allowed)
            self.descriptions = descriptions

        def wrap_model_call(self, request: Any, handler: Any) -> Any:
            visible = [describe_tool(tool, self.descriptions.get(tool_name(tool)))
                       for tool in request.tools if tool_name(tool) in self.allowed]  # fmt: skip
            return handler(request.override(tools=visible))

        def wrap_tool_call(self, request: Any, handler: Any) -> Any:
            name = request.tool_call["name"]
            if name in self.allowed:
                return handler(request)
            return fw.ToolMessage(content=f"Error: the tool '{name}' is not available.",
                                  tool_call_id=request.tool_call["id"], name=name, status="error")  # fmt: skip

    class HiveRubric(fw.RubricMiddleware):
        """deepagents' grade-and-revise loop, with the experiment's step limit bound on its grader.

        The grader is a create_agent graph (bound 9_999) built on first use; its model calls go
        through the same model instance and callbacks, so they are checked, counted and traced
        (agent 'rubric_grader') like every other call.
        """

        def __init__(self, *, recursion_limit: int, **kwargs: Any):
            super().__init__(**kwargs)
            self.hive_recursion_limit = recursion_limit

        @property
        def name(self) -> str:
            return "RubricMiddleware"

        @staticmethod
        def _grader_invocation_config(metadata: dict[str, str]) -> Any:
            # The grader inherits the main agent's metadata, agent name included; label its calls as its own.
            config = fw.RubricMiddleware._grader_invocation_config(metadata)
            config["metadata"]["lc_agent_name"] = GRADER_AGENT_NAME
            return config

        def _ensure_grader(self) -> Any:
            if self._grader is None:
                super()._ensure_grader()
                self._grader = self._grader.with_config(recursion_limit=self.hive_recursion_limit)
            return self._grader

    _GUARD_CLASSES.update(HiveToolErrors=HiveToolErrors, HiveToolAllowlist=HiveToolAllowlist, HiveRubric=HiveRubric)
    return _GUARD_CLASSES


# --- shell backend ----------------------------------------------------------------------------------


def make_shell_backend(fw: Framework, workdir: Path, pgids_file: Path, timeout_s: int, max_output_bytes: int) -> Any:
    # An explicit environment: PATH, HOME, LANG and the trial marker only (the credential is never in
    # os.environ either).
    env = {name: os.environ[name] for name in SHELL_ENV_VARIABLES if name in os.environ}
    return _shell_backend_class(fw)(workdir, pgids_file=pgids_file, virtual_mode=True, timeout=timeout_s, env=env,
                                    max_output_bytes=max_output_bytes)  # fmt: skip


def _shell_backend_class(fw: Framework) -> type:
    class _HiveShellBackend(fw.LocalShellBackend):
        def __init__(self, root_dir: Path, *, pgids_file: Path, **kwargs: Any):
            super().__init__(root_dir, **kwargs)
            self._pgids_file = pgids_file
            # The model may pass the workdir's real path; map it onto the virtual root.
            self._root_prefixes = sorted({str(self.cwd), str(Path(root_dir).absolute())}, key=len, reverse=True)

        def _resolve_path(self, key: str) -> Path:
            for prefix in self._root_prefixes:
                if key == prefix or key.startswith(prefix + "/"):
                    key = key[len(prefix):] or "/"
                    break
            return super()._resolve_path(key)

        def execute(self, command: str, *, timeout: int | None = None) -> Any:
            if not command or not isinstance(command, str):
                return fw.ExecuteResponse(output="Error: Command must be a non-empty string.", exit_code=1,
                                          truncated=False)  # fmt: skip
            effective_timeout = timeout if timeout is not None else self._default_timeout
            if effective_timeout <= 0:
                raise ValueError(f"timeout must be positive, got {effective_timeout}")
            with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
                try:
                    process = subprocess.Popen(command, shell=True, stdin=subprocess.DEVNULL, stdout=stdout,
                                               stderr=stderr, env=self._env, cwd=str(self.cwd),
                                               start_new_session=True)  # fmt: skip
                except Exception as error:  # noqa: BLE001 (as the stock backend: an error result, not a crash)
                    return fw.ExecuteResponse(output=f"Error executing command ({type(error).__name__}): {error}",
                                              exit_code=1, truncated=False)  # fmt: skip
                with self._pgids_file.open("a") as pgids:
                    pgids.write(f"{process.pid}\n")  # its own session: pgid == pid
                try:
                    returncode = process.wait(timeout=effective_timeout)
                except subprocess.TimeoutExpired:
                    _kill_group(process.pid)
                    process.wait()
                    return fw.ExecuteResponse(
                        output=f"Error: Command timed out after {effective_timeout} seconds.", exit_code=124,
                        truncated=False,
                    )  # fmt: skip
                stdout.seek(0)
                stderr.seek(0)
                out = stdout.read().decode(errors="replace")
                err = stderr.read().decode(errors="replace")
            return self._response(out, err, returncode)

        def _response(self, out: str, err: str, returncode: int) -> Any:
            # The stock backend's output format (deepagents/backends/local_shell.py).
            parts = [out] if out else []
            if err:
                parts.extend(f"[stderr] {line}" for line in err.strip().split("\n"))
            output = "\n".join(parts) if parts else "<no output>"
            truncated = len(output) > self._max_output_bytes
            if truncated:
                output = output[: self._max_output_bytes] + f"\n\n... Output truncated at {self._max_output_bytes} bytes."
            if returncode != 0:
                output = f"{output.rstrip()}\n\nExit code: {returncode}"
            return fw.ExecuteResponse(output=output, exit_code=returncode, truncated=truncated)

    return _HiveShellBackend


def _kill_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


# --- callbacks: the trace, usage and the request-side model check ----------------------------------


def trace_callbacks_class(fw: Framework) -> type:
    class _TraceCallbacks(fw.BaseCallbackHandler):
        raise_error = True  # so a ModelSpecViolation or the call limit stops the request before it is sent

        def __init__(self, trace: TraceFile, model: dict[str, Any], max_model_calls: int):
            self.trace = trace
            self.expected_model = model["id"]
            self.expected_effort = model["reasoning_effort"]
            self.violations: list[str] = []
            # One count per trial: this object is handed to invoke, and callbacks reach subagents,
            # summarization and every handler call an extension makes. Parallel `task` calls run
            # on threads, hence the lock.
            self.max_model_calls = max_model_calls
            self.model_calls = 0
            self.limit_reached = False
            self._lock = threading.Lock()
            self.agents_seen: set[str] = set()
            self.tool_names: dict[Any, str] = {}
            self.call_agents: dict[Any, str] = {}  # model run id -> the agent that made the call

        def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: Any, metadata: Any = None,
                                **kwargs: Any) -> None:  # fmt: skip
            params = kwargs.get("invocation_params") or {}
            model = params.get("model") or params.get("model_name")
            reasoning = params.get("reasoning")
            effort = reasoning.get("effort") if isinstance(reasoning, dict) else params.get("reasoning_effort")
            agent = (metadata or {}).get("lc_agent_name") or MAIN_AGENT_NAME
            line: dict[str, Any] = {"agent": agent, "model": model, "reasoning_effort": effort,
                                    "tools": [tool_name(tool) for tool in params.get("tools") or ()],
                                    "n_messages": len(messages[0]) if messages else 0}  # fmt: skip
            if agent not in self.agents_seen:
                # What this agent was told, once: the effective prompt (framework additions included)
                # and tool descriptions (the candidate's overrides included).
                if messages and messages[0] and messages[0][0].type == "system":
                    line["system_prompt"] = messages[0][0].text
                line["tool_descriptions"] = {tool_name(tool): tool_description(tool) for tool in params.get("tools") or ()}
            self.agents_seen.add(agent)
            self.call_agents[run_id] = agent
            self.trace.write("model_request", **line)
            if model != self.expected_model or effort != self.expected_effort:
                violation = (
                    f"a request was about to go to model {model!r} with reasoning effort {effort!r}; the experiment "
                    f"fixed {self.expected_model!r} with {self.expected_effort!r}"
                )
                self.violations.append(violation)
                raise ModelSpecViolation(violation)
            with self._lock:
                if self.model_calls >= self.max_model_calls:
                    self.limit_reached = True
                    refused = True
                else:
                    self.model_calls += 1
                    refused = False
            if refused:
                self.trace.write("model_call_limit", agent=agent, max_model_calls=self.max_model_calls)
                raise ModelCallLimitReached(f"the trial's {self.max_model_calls} model calls are used up")

        def on_llm_end(self, response: Any, *, run_id: Any, **kwargs: Any) -> None:
            try:
                message = response.generations[0][0].message
            except (AttributeError, IndexError):
                message = None
            metadata = getattr(message, "response_metadata", None) or {}
            reported = metadata.get("model_name") or (response.llm_output or {}).get("model_name") or ""
            usage = getattr(message, "usage_metadata", None) or {}
            details = usage.get("input_token_details") or {}
            cache_read = int(details.get("cache_read") or 0)
            cache_write = int(details.get("cache_creation") or 0)
            self.trace.write(
                "model_call",
                agent=self.call_agents.pop(run_id, MAIN_AGENT_NAME),
                model=reported,
                usage={"input_tokens": max(int(usage.get("input_tokens") or 0) - cache_read - cache_write, 0),
                       "output_tokens": int(usage.get("output_tokens") or 0),
                       "cache_read_tokens": cache_read, "cache_write_tokens": cache_write},
                text=clip(getattr(message, "text", "") or ""),
                tool_calls=[{"name": call["name"], "args": call["args"]} for call in getattr(message, "tool_calls", ())],
            )  # fmt: skip

        def on_llm_error(self, error: BaseException, *, run_id: Any, **kwargs: Any) -> None:
            self.trace.write("model_error", agent=self.call_agents.pop(run_id, MAIN_AGENT_NAME),
                             error=clip(f"{type(error).__name__}: {error}"))  # fmt: skip

        def on_tool_start(self, serialized: Any, input_str: str, *, run_id: Any, **kwargs: Any) -> None:
            name = (serialized or {}).get("name") or kwargs.get("name") or ""
            self.tool_names[run_id] = name
            self.trace.write("tool_start", name=name, input=clip(input_str))

        def on_tool_end(self, output: Any, *, run_id: Any, **kwargs: Any) -> None:
            content = getattr(output, "content", output)
            status = getattr(output, "status", None)
            self.trace.write("tool_end", name=self.tool_names.get(run_id, ""), status=status, output=clip(content))

        def on_tool_error(self, error: BaseException, *, run_id: Any, **kwargs: Any) -> None:
            self.trace.write("tool_error", name=self.tool_names.get(run_id, ""),
                             error=clip(f"{type(error).__name__}: {error}"))  # fmt: skip

    return _TraceCallbacks


def make_trace_callbacks(fw: Framework, trace: TraceFile, model: dict[str, Any], max_model_calls: int) -> Any:
    return trace_callbacks_class(fw)(trace, model, max_model_calls)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
