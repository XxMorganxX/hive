"""The Deep Agents adapter, controller side: the only HIVE code that knows a Deep Agents
candidate's layout and how a trial of it is launched.

A Deep Agents candidate is a directory of files this adapter owns (see VALVES.md): a
system prompt, extensions (LangChain `AgentMiddleware` and tools, in Python) and skills.
The framework never runs in the controller. Each trial is one subprocess:

    <python_path> -I runner.py <trace_dir>/run_spec.json      (cwd = the trial workdir)

`python_path` is the interpreter of the pinned venv `.venvs/deepagents` (see
scripts/setup-framework-venvs.sh), and runner.py imports only the stdlib and the framework.
Why a subprocess, not an import: candidate code must not run in the controller; a timeout
must be able to stop the run; the framework needs openai 3.x, which conflicts with the other
framework venvs; and deepagents keeps process-global profile registries an extension could
mutate. This module therefore imports only the stdlib and hive.

Behaviour below was checked against deepagents 0.7.28 / langchain 1.4.6 / langchain-core
1.6.12 / langchain-openai 1.7.2 (installed source and offline runs):

- The subprocess environment is built from nothing: PATH, LANG and a fresh HOME under the trace
  dir. LangSmith tracing turns on from LANGSMITH_* / LANGCHAIN_* variables and the OpenAI SDK
  honours OPENAI_BASE_URL, so an inherited environment could leak traces or redirect the model
  (P3, P10). `-I` keeps PYTHONPATH, user site-packages and the script directory off sys.path.
- Model access goes on the runner's stdin as one JSON line, never in its environment, argv or
  the run spec: a process's exec-time environment stays readable by its children
  (`ps eww $PPID`), so the agent's own shell could print it into the trace.
  - With a `ModelEndpoint` (the controller's model gateway; every real provider): the line is
    `{"endpoint": {"base_url": ..., "api_key": <per-trial token>}}` and the runner builds
    `ChatOpenAI(base_url=..., api_key=token)`. The real provider key never enters the trial,
    and this adapter never reads it. The gateway decides P3 (model and effort) and P12 (usage
    and cost) for every request, including any an extension sends past the runner.
  - Legacy, without an endpoint (provider "openai" only): `{"credentials": {"OPENAI_API_KEY":
    ...}}`, read from the controller's environment when the trial starts. The real key is then
    in the trial process, next to candidate code, and nothing outside it checks or bills the
    calls; kept only for running the adapter without a gateway.
- The verdict comes from the runner's result.json and trace.jsonl, read by
  hive.agents.runner_protocol, never from the exit code (P8). The trace's model check and token
  counts are a second line behind the gateway: the reported usage carries tokens but no dollars,
  because cost is priced once, from the gateway's ledger (`[model] prices`, hive.pricing).
- The framework starts shell commands in sessions of their own, so the runner lists their
  process groups in child_pgids.txt and the process helper kills them after every trial.
- validate() never runs candidate code: each extension is parsed with `ast` and checked for
  the entry convention and for APIs that would switch the model (P3). Importing an
  extension happens only in the runner, and a file that fails there is reported in the
  load report, which the controller checks (hive.extensions.load_problem).

In a container (`[execution] backend = "docker"`, hive/sandbox). `build(..., sandbox=backend)`
checks the pinned image (hive.sandbox.images.DEEPAGENTS_IMAGE: present, built from this
adapter's requirements.txt) and asks the image's interpreter for its deepagents version, the
same check as on the host; `python_path` is then unused. `run(..., sandbox=trial)` runs the same
runner and run spec in the image's venv, with every path resolved (mounts appear at their
resolved host paths). Mounted at their host paths: the workdir and trace dir (read-write), and
read-only the candidate root, runner.py and the scripted turns file when there is one. The
environment is the same LANG and HOME as on the host; the backend drops PATH (the image's is
used) and adds the proxy variables. The legacy no-endpoint path, which hands the provider key
to the runner, is refused in a container: the key never enters one.
"""

from __future__ import annotations

import ast
import json
import keyword
import math
import os
import re
import string
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from hive.agents.process import run_process_group
from hive.agents.references import missing_reference_problems
from hive.agents.runner_protocol import RESULT_FILE, TRACE_FILE, interpret_runner
from hive.candidate import MANIFEST, Candidate, content_files
from hive.contracts import (
    EXTENSIONS_DIR,
    AgentResult,
    ExtensionSpec,
    LifecyclePoint,
    ModelEndpoint,
    ModelSpec,
    Task,
    Usage,
)
from hive.agents.deepagents.surface import DEEPAGENTS_SURFACE
from hive.agents.deepagents.valves import (
    BUILTIN_TOOLS,
    DEFAULT_TOOLS,
    FILESYSTEM_TOOLS,
    SUBAGENT_TOOL,
    resolve_valves,
    valve_problems,
)
from hive.pricing import Prices
from hive.sandbox.docker import ContainerRun, DockerBackend, DockerTrial, Mount
from hive.sandbox.images import DEEPAGENTS_IMAGE, ImageSpec

__all__ = ["DEEPAGENTS_SURFACE", "DEFAULT_TOOLS", "FILESYSTEM_TOOLS", "DeepAgentsAdapter"]

# The version every fact in this module, the runner, VALVES.md and EXTENSIONS_API.md was
# checked against (P13). requirements.txt pins the whole lock around it.
DEEPAGENTS_VERSION = "0.7.28"

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "runner.py"
VALVES_DOC = HERE / "VALVES.md"
EXTENSIONS_API_DOC = HERE / "EXTENSIONS_API.md"
WORKDIR_PROMPT = HERE / "WORKDIR_PROMPT.md"
# The pinned framework's own API source, vendored for the overseer (see its README.md).
REFERENCE_DIR = HERE / "reference"

RUN_SPEC_FILE = "run_spec.json"
CHILD_PGIDS_FILE = "child_pgids.txt"
STDOUT_FILE = "runner.stdout"
STDERR_FILE = "runner.stderr"
HOME_DIR = "home"
# Where deepagents puts evicted tool results and summarized history: the trace, not the graded workdir.
ARTIFACTS_DIR = "artifacts"

SYSTEM_PROMPT_FILE = "SYSTEM.md"
PROMPT_SUFFIX_FILE = "PROMPT_SUFFIX.md"
SKILLS_DIR = "skills"
SKILL_FILE = "SKILL.md"
SUBAGENTS_DIR = "subagents"
TOOL_DESCRIPTIONS_DIR = "tool_descriptions"
PROMPTS_DIR = "prompts"
MEMORY_DIR = "memory"
MEMORY_FILE = "AGENTS.md"
RUBRIC_DIR = "rubric"
RUBRIC_FILE = "RUBRIC.md"
GRADER_FILE = "GRADER.md"
EXTENSION_SUFFIX = ".py"
PACKAGE_ENTRY = "__init__.py"
ENTRY_FUNCTION = "extension"
SCHEMA_SUFFIX = ".schema.json"
ALLOWED_FILES = {MANIFEST, "README.md", SYSTEM_PROMPT_FILE, PROMPT_SUFFIX_FILE}
ALLOWED_DIRS = {EXTENSIONS_DIR, SKILLS_DIR, SUBAGENTS_DIR, TOOL_DESCRIPTIONS_DIR, PROMPTS_DIR, MEMORY_DIR, RUBRIC_DIR}
ALLOWED_TOP_LEVEL = ALLOWED_FILES | ALLOWED_DIRS
# Files Python could import without parsing source: the AST checks would never see them.
COMPILED_SUFFIXES = (".pyc", ".pyo", ".pyd", ".so", ".dylib", ".dll")

# prompts/<name>.md -> the template fields deepagents fills in with str.format (all required).
# The others are used verbatim. Any other `{...}` would break the format call mid-run.
PROMPT_TEMPLATE_FIELDS: Mapping[str, tuple[str, ...] | None] = {
    "filesystem": None,  # FilesystemMiddleware(system_prompt=)
    "skills": ("skills_locations", "skills_load_warnings", "skills_list"),  # SkillsMiddleware(system_prompt=)
    "memory": ("agent_memory",),  # MemoryMiddleware(system_prompt=)
    "summary": ("messages",),  # SummarizationMiddleware(summary_prompt=)
    "general_purpose": None,  # the general-purpose subagent's system prompt
    "planning": None,  # TodoListMiddleware(system_prompt=)
}
TASK_DESCRIPTION_FIELDS = ("available_agents",)  # tool_descriptions/task.md, formatted by SubAgentMiddleware

# Subagent frontmatter (subagents/<name>.md); the body is its system prompt.
SUBAGENT_KEYS = ("name", "description", "tools", "skills", "middleware", "mode", "response_schema")
SUBAGENT_LIST_KEYS = ("tools", "skills", "middleware")
SUBAGENT_MODES = ("isolated", "fork")
# SubAgent / CompiledSubAgent / AsyncSubAgent keys a candidate must not set, with why (see surface.py).
FORBIDDEN_SUBAGENT_KEYS: Mapping[str, str] = {
    "model": "the model is fixed by the experiment (P3)",
    "interrupt_on": "trials are headless; a pause would end the run unfinished",
    "permissions": "file permission rules don't bind the shell; use the subagent's tools list",
    "system_prompt": "the file's body is the subagent's system prompt",
    "runnable": "a prebuilt graph would run outside HIVE's guards",
    "graph_id": "remote subagents run outside HIVE's guards and the model gateway",
    "url": "remote subagents run outside HIVE's guards and the model gateway",
    "headers": "remote subagents run outside HIVE's guards and the model gateway",
}
GENERAL_PURPOSE_NAME = "general-purpose"
RESERVED_AGENT_NAMES = ("main",)  # the runner's label for the main agent's stack and trace lines

# ModelSpec.thinking is passed to OpenAI as the reasoning effort, unchanged.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
DEFAULT_THINKING = "low"
# Provider -> the environment variable its credential comes from on the legacy path (a run
# without a gateway endpoint). "scripted" replays canned turns for tests and needs none; there
# are deliberately no Bedrock, Anthropic or Google paths, so a typo can never fall through to a
# default cloud provider.
PROVIDER_CREDENTIALS: Mapping[str, str | None] = {"openai": "OPENAI_API_KEY", "scripted": None}
# What the runner's trace is priced at: nothing. Dollars come only from the gateway's ledger,
# so the token counts this adapter reports are never mistaken for the authoritative spend (P12).
UNPRICED = Prices(input=0.0, output=0.0)

DEFAULT_SETTINGS: Mapping[str, Any] = {
    "python_path": None,  # required: the pinned venv's interpreter
    "deepagents_version": DEEPAGENTS_VERSION,
    "timeout_s": 600,  # wall clock per trial, enforced by killing the process
    "term_grace_s": 5.0,  # between SIGTERM and SIGKILL on a timeout
    "max_model_calls": 100,  # per trial: every request through the agent's chat model, subagent and retries included
    "recursion_limit": 1000,  # LangGraph super-steps: model, tool and middleware nodes all count
    "shell_timeout_s": 120,  # default per `execute` command
    "provider_timeout_s": 120,  # per model request
    "max_retries": 2,  # per model request, inside the OpenAI SDK; each retry is a gateway call
    "scripted_turns_path": None,  # provider "scripted" only: the turns the test model replays
}
_POSITIVE_NUMBERS = ("timeout_s", "provider_timeout_s")
# Settings that used to exist, with where their job went, so an old config fails with a pointer.
REMOVED_SETTINGS: Mapping[str, str] = {
    "prices": "cost now comes from the model gateway's ledger; move the table to [model] prices",
}
_POSITIVE_INTEGERS = ("max_model_calls", "recursion_limit", "shell_timeout_s")

VERSION_CHECK_TIMEOUT_S = 60
VERSION_CHECK_CODE = "import importlib.metadata as m; print(m.version('deepagents'))"

# Names an extension must not use: each builds or swaps a chat model or a provider profile,
# which would change the model the experiment fixed (P3). validate() rejects them statically,
# and since a static scan can be dodged, the runner also checks every request made through the
# agent's chat model and the controller every reply the runner traced. All of this is in-process
# detection, a second line: extension code runs in the runner's process and can reach the model
# object's token and provider client. The boundary is the gateway, which checks, counts and
# bills every request made with the trial's token, including one sent through that client
# directly (which the runner neither checks, counts nor traces).
FORBIDDEN_NAMES = (
    "ChatOpenAI", "AzureChatOpenAI", "ChatAnthropic", "ChatAnthropicVertex", "ChatGoogleGenerativeAI",
    "ChatBedrock", "ChatBedrockConverse", "init_chat_model", "register_harness_profile",
    "register_provider_profile", "HarnessProfile", "HarnessProfileConfig", "ProviderProfile",
    # Shipped middleware that builds or calls a model of its own.
    "ModelFallbackMiddleware", "LLMToolSelectorMiddleware", "LLMToolEmulator", "SummarizationMiddleware",
    "create_summarization_middleware", "SummarizationToolMiddleware", "RubricMiddleware",
)  # fmt: skip
FORBIDDEN_OVERRIDE_KEYWORDS = ("model", "model_settings")
# Names that build an agent, a subagent stack or a hosted tool of their own. Such an agent would run
# outside HIVE's guards (tool allowlist, step limit, trace labels), and hosted tools bill outside
# token usage (P12). Topology is declarative instead: subagents/<name>.md, built by the runner.
FORBIDDEN_AGENT_NAMES = (
    "create_deep_agent", "create_agent", "SubAgentMiddleware", "AsyncSubAgentMiddleware",
    "ProviderToolSearchMiddleware",
)  # fmt: skip

SKILL_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
EXTENSION_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

ENTRY_CONVENTION = (
    "define a top-level, synchronous function `def extension():` taking no arguments and returning a "
    "list whose items are `langchain.agents.middleware.AgentMiddleware` instances (subclasses, or the "
    "objects the `@before_model` / `@wrap_tool_call` / ... decorators return), "
    "`langchain_core.tools.BaseTool` instances (e.g. made with `@tool`) and/or plain functions with a "
    "docstring (made into tools). An extension is `extensions/<name>.py` or a package "
    "`extensions/<name>/__init__.py`; `<name>` is a Python identifier, and it is how [valves.main], "
    "general_purpose_middleware and a subagent's `middleware` name it. The runner calls `extension()` "
    "once for every agent (stack) that names it, so each agent gets fresh objects. Middleware is applied "
    "in list order (first = outermost), after the deepagents core stack; tools are added to that agent, "
    "and each tool's name must also be in the `tools` valve. Hooks must be sync methods: the runner uses "
    "the sync invoke path, so an async-only hook fails to load. Extensions are imported as modules of one "
    "private package, so a package imports its own modules relatively (`from .rules import X`) and reads "
    "its data files with `Path(__file__).parent`; the candidate directory is never on sys.path."
)

LIFECYCLE: tuple[LifecyclePoint, ...] = (
    LifecyclePoint(
        id="before_run",
        support="supported",
        native_api="AgentMiddleware.before_agent(self, state, runtime) -> dict | None (or @before_agent)",
        can_modify="Return a state update, e.g. {'messages': [HumanMessage(...)]} (appended by the add_messages "
        "reducer). With @hook_config(can_jump_to=['end']) return {'jump_to': 'end'} to end before any model call.",
        caveats="Once per run of each agent whose stack has the extension: once for the main agent, and once per "
        "`task` call for a subagent.",
    ),
    LifecyclePoint(
        id="system_prompt",
        support="supported",
        native_api="AgentMiddleware.wrap_model_call + request.override(system_message=SystemMessage(...)); "
        "@dynamic_prompt",
        can_modify="The system message of that one model call (request.system_prompt is its current text). "
        "Not persisted: rewrite it on every call.",
        caveats="The base prompt is SYSTEM.md plus HIVE's working-directory note and PROMPT_SUFFIX.md (a subagent's: "
        "its file's body plus the suffix). The filesystem and planning sections are already in it; SkillsMiddleware "
        "and MemoryMiddleware (inner to yours) append the skills list and memory after you. Static text belongs in "
        "those files and prompts/*.md, not in code.",
    ),
    LifecyclePoint(
        id="before_model_call",
        support="supported",
        native_api="AgentMiddleware.before_model(self, state, runtime) -> dict | None; or wrap_model_call + "
        "request.override(messages=[...])",
        can_modify="before_model: a state update (messages are appended; remove one with RemoveMessage(id=...)). "
        "wrap_model_call: the messages sent on that one call.",
        caveats="before_model edits persist in state for every later call; wrap_model_call edits apply to one "
        "call only.",
    ),
    LifecyclePoint(
        id="after_model_call",
        support="supported",
        native_api="AgentMiddleware.after_model(self, state, runtime) -> dict | None; or wrap_model_call "
        "inspecting handler(request)",
        can_modify="after_model: a state update; with @hook_config(can_jump_to=['model']) return "
        "{'jump_to': 'model'} to call the model again. wrap_model_call: inspect the ModelResponse, call "
        "handler again to retry, or return a different AIMessage.",
        caveats="A jump_to retry keeps the first reply in state; a retry inside wrap_model_call discards it. "
        "Every retry is a paid model call and counts toward the trial's model-call limit.",
    ),
    LifecyclePoint(
        id="wrap_model_call",
        support="supported",
        native_api="AgentMiddleware.wrap_model_call(self, request: ModelRequest, handler) -> ModelResponse | "
        "AIMessage (or @wrap_model_call)",
        can_modify="request.override(messages=, system_message=, tools=, tool_choice=) before calling "
        "handler; call handler zero or more times; short-circuit by returning an AIMessage.",
        caveats="Never override model= or model_settings=: the model and its reasoning effort are fixed (P3), "
        "and HIVE checks every request sent through the agent's chat model (each handler call) and every reply "
        "(model_mismatch). Each handler call is one model call toward the trial's model-call limit, which every "
        "agent (main, subagents, the rubric grader, summarization) shares. The first middleware in your list is "
        "the outermost.",
    ),
    LifecyclePoint(
        id="before_tool_call",
        support="supported",
        native_api="AgentMiddleware.wrap_tool_call(self, request: ToolCallRequest, handler) -> ToolMessage | "
        "Command (or @wrap_tool_call)",
        can_modify="request.tool_call (name, args, id): rewrite it with request.override(tool_call={...}); "
        "block the call by returning ToolMessage(content=..., tool_call_id=request.tool_call['id'], "
        "status='error') without calling handler.",
        caveats="An exception raised by your hook ends the run as extension_error. An exception raised by the "
        "tool itself becomes an error ToolMessage (HIVE adds ToolErrorMiddleware inside your middleware). "
        "A middleware named like a deepagents stack entry or a HIVE guard fails to load "
        "(harness_load_error), except the 'SummarizationMiddleware' slot.",
    ),
    LifecyclePoint(
        id="after_tool_call",
        support="supported",
        native_api="AgentMiddleware.wrap_tool_call: result = handler(request), then return a new ToolMessage",
        can_modify="The ToolMessage the model sees (content, status), or a langgraph Command.",
        caveats="Only in the stacks that name the extension: [valves.main] middleware (default: every extension), "
        "general_purpose_middleware (default: the main list) and each subagent's `middleware` (default: none).",
    ),
    LifecyclePoint(
        id="register_tool",
        support="supported",
        native_api="Return a BaseTool (langchain_core.tools.tool) or a plain function with a docstring from "
        "extension(), or set the `tools` class attribute of an AgentMiddleware",
        can_modify="Adds a tool the model can call, with the schema inferred from its signature and docstring.",
        caveats="Its name must be listed in the `tools` valve, or the extension fails to load "
        "(harness_load_error). A tool must not reuse a built-in tool's name. A dict (provider-hosted) tool fails to "
        "load: hosted tools bill outside token usage (P12). tool_descriptions/<name>.md replaces its description; "
        "[valves.skills] gated_tools hides it until a skill that lists it is read.",
    ),
    LifecyclePoint(
        id="compaction",
        support="supported",
        native_api="[valves.summarization] (trigger, keep, trim, argument truncation, on/off, the compact_conversation "
        "tool) and prompts/summary.md configure deepagents' summarizer, which the runner builds in every stack with "
        "the experiment's model. In code: a middleware whose `name` is 'SummarizationMiddleware' replaces it in the "
        "stacks that name the extension (e.g. a ContextEditingMiddleware subclass with `name` overridden; the only "
        "stack name an extension may take, and only one extension may take it); or trim messages in before_model / "
        "wrap_model_call",
        can_modify="When and how the conversation is shortened before model calls.",
        caveats="extension() gets no model and building one is forbidden (P3), so a model-written summary comes only "
        "from the built-in summarizer, configured by the valves. compact_tool needs the built-in summarizer in that "
        "stack.",
    ),
    LifecyclePoint(
        id="after_run",
        support="supported",
        native_api="AgentMiddleware.after_agent(self, state, runtime) -> dict | None (or @after_agent)",
        can_modify="A state update; with @hook_config(can_jump_to=['model']) return {'jump_to': 'model'} "
        "(plus e.g. a new HumanMessage) to continue the run.",
        caveats="A run is completed only when it ends on a reply with no tool calls. Continuations count toward "
        "the trial's model-call limit. rubric/RUBRIC.md turns on deepagents' own grade-and-revise loop here "
        "(RubricMiddleware, runner-built), so code is needed only for checks it can't express.",
    ),
)

FORBIDDEN_APIS = (
    "ModelRequest.override(model=...) or setting request.model",
    "ModelRequest.override(model_settings=...) (it changes the reasoning effort and other model parameters)",
    "constructing any chat model: ChatOpenAI, init_chat_model, ChatAnthropic, ... (the model is fixed, P3)",
    "middleware that builds or calls a model of its own: ModelFallbackMiddleware, LLMToolSelectorMiddleware, "
    "LLMToolEmulator, SummarizationMiddleware (langchain's or deepagents'), SummarizationToolMiddleware, "
    "RubricMiddleware (the runner builds the last three from the valves)",
    "building agents or subagent stacks in code: create_deep_agent, create_agent, SubAgentMiddleware, "
    "AsyncSubAgentMiddleware (declare subagents in subagents/<name>.md), and hosted tools: "
    "ProviderToolSearchMiddleware or a dict tool (P12)",
    "deepagents.register_harness_profile / register_provider_profile / HarnessProfile",
    "reading provider credentials (OPENAI_API_KEY, or the token the model object holds) or setting OPENAI_BASE_URL",
    "calling the provider client behind the model directly (request.model.client / root_client, openai.OpenAI): "
    "such calls skip the runner's checks and trace; the model gateway still checks and bills them, and refuses "
    "any other model or effort (model_mismatch), so they are forbidden and never free",
)


class DeepAgentsVersionMismatch(RuntimeError):
    """The venv's deepagents is not the version the experiment pinned (P13)."""


# --- validation ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtensionEntry:
    """One extension: a file `extensions/<name>.py` or a package `extensions/<name>/__init__.py`."""

    name: str
    path: str  # candidate-relative, as the load report names it: "extensions/x.py" or "extensions/x"
    file: Path  # the entry file the runner imports


@dataclass(frozen=True)
class SubagentDefinition:
    """subagents/<name>.md, parsed. `tools` None means the `tools` valve without `task`."""

    name: str
    description: str
    system_prompt: str
    tools: tuple[str, ...] | None
    skills: tuple[str, ...]
    middleware: tuple[str, ...]
    mode: str
    response_schema: str | None  # a file name in subagents/


@dataclass(frozen=True)
class DeepAgentsLayout:
    """The adapter-owned files of a candidate, as absolute paths, plus anything that doesn't fit."""

    system_prompt: Path | None
    extensions: tuple[ExtensionEntry, ...]
    skills_dir: Path | None
    problems: tuple[str, ...]
    skill_names: tuple[str, ...] = ()
    subagents: tuple[SubagentDefinition, ...] = ()
    schemas: Mapping[str, Path] = field(default_factory=dict)  # file name in subagents/ -> path
    tool_descriptions: Mapping[str, Path] = field(default_factory=dict)  # tool name -> path
    prompts: Mapping[str, Path] = field(default_factory=dict)  # prompts/<name>.md stem -> path
    prompt_suffix: Path | None = None
    memory_dir: Path | None = None
    rubric: Path | None = None
    grader_prompt: Path | None = None


def read_layout(root: Path) -> DeepAgentsLayout:
    """Classify every content file. Uses the candidate's own file list, so hashed == checked."""
    problems: list[str] = []
    skill_files: dict[str, set[str]] = {}
    packages: dict[str, list[PurePosixPath]] = {}
    entries: list[ExtensionEntry] = []
    found: dict[str, dict[str, Path]] = {name: {} for name in ALLOWED_DIRS}
    for relative in content_files(root):
        parts = PurePosixPath(relative.as_posix()).parts
        top, where = parts[0], relative.as_posix()
        if top not in ALLOWED_TOP_LEVEL:
            problems.append(f"unknown top-level entry '{top}' (allowed: {', '.join(sorted(ALLOWED_TOP_LEVEL))})")
        elif top in ALLOWED_DIRS and len(parts) == 1:
            problems.append(f"'{top}' must be a directory")
        elif top in ALLOWED_FILES and len(parts) > 1:
            problems.append(f"'{top}' must be a file, not a directory")
        elif top == EXTENSIONS_DIR and len(parts) > 2:
            packages.setdefault(parts[1], []).append(PurePosixPath(*parts[2:]))
        elif top == EXTENSIONS_DIR:
            path = PurePosixPath(parts[1])
            if path.suffix != EXTENSION_SUFFIX:
                problems.append(f"'{where}': an extension is a Python file ending in .py or a package directory; "
                                "data files belong inside a package")  # fmt: skip
            elif _extension_name_problem(path.stem, where) is not None:
                problems.append(_extension_name_problem(path.stem, where))
            else:
                entries.append(ExtensionEntry(path.stem, where, root / relative))
                problems.extend(extension_problems(root / relative, where))
        elif top == SKILLS_DIR:
            if len(parts) == 2:
                problems.append(f"'{where}': skills/ may only contain skill directories")
            else:
                skill_files.setdefault(parts[1], set()).add("/".join(parts[2:]))
        elif top in ALLOWED_DIRS:
            if len(parts) > 2:
                problems.append(f"'{where}': {top}/ holds files only, no subdirectories")
            else:
                found[top][parts[1]] = root / relative

    for name, files in sorted(packages.items()):
        entry, package_problems = _read_package(root, name, files)
        problems += package_problems
        if entry is not None:
            entries.append(entry)

    skills_root = root / SKILLS_DIR
    for name in sorted(skill_files):
        if SKILL_FILE not in skill_files[name]:
            problems.append(f"'skills/{name}' has no {SKILL_FILE}")
        else:
            problems.extend(skill_problems(skills_root / name))

    subagents, schemas, subagent_problems = _read_subagents(found[SUBAGENTS_DIR])
    prompts, prompt_problems = _read_prompts(found[PROMPTS_DIR])
    descriptions, description_problems = _read_tool_descriptions(found[TOOL_DESCRIPTIONS_DIR])
    memory_dir, rubric, grader, other_problems = _read_memory_and_rubric(root, found[MEMORY_DIR], found[RUBRIC_DIR])
    problems += subagent_problems + prompt_problems + description_problems + other_problems

    system_prompt = root / SYSTEM_PROMPT_FILE
    if system_prompt.is_file() and not _text(system_prompt).strip():
        problems.append(f"{SYSTEM_PROMPT_FILE} is empty; delete it to run without a system prompt of your own")
    suffix = root / PROMPT_SUFFIX_FILE
    if suffix.is_file() and not _text(suffix).strip():
        problems.append(f"{PROMPT_SUFFIX_FILE} is empty; delete it to run without a suffix")
    return DeepAgentsLayout(
        system_prompt=system_prompt if system_prompt.is_file() else None,
        extensions=tuple(sorted(entries, key=lambda entry: entry.path)),
        skills_dir=skills_root if skill_files else None,
        problems=tuple(problems),
        skill_names=tuple(sorted(skill_files)),
        subagents=subagents,
        schemas=schemas,
        tool_descriptions=descriptions,
        prompts=prompts,
        prompt_suffix=suffix if suffix.is_file() else None,
        memory_dir=memory_dir,
        rubric=rubric,
        grader_prompt=grader,
    )


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _extension_name_problem(name: str, where: str) -> str | None:
    # The runner imports `extensions/<name>` as a module of a private package, so the name must be one.
    if EXTENSION_NAME.match(name) and not keyword.iskeyword(name):
        return None
    return f"'{where}': an extension's name must be a Python identifier (letters, digits, underscores), got '{name}'"


def _read_package(root: Path, name: str, files: list[PurePosixPath]) -> tuple[ExtensionEntry | None, list[str]]:
    """extensions/<name>/: an __init__.py entry plus helper modules and data files, all checked."""
    where = f"{EXTENSIONS_DIR}/{name}"
    problems = []
    if PurePosixPath(PACKAGE_ENTRY) not in files:
        problems.append(f"'{where}' is a directory without {PACKAGE_ENTRY}: an extension package needs one, "
                        "and single-file extensions sit directly in extensions/")  # fmt: skip
    name_problem = _extension_name_problem(name, where)
    if name_problem is not None:
        problems.append(name_problem)
    for file in sorted(files):
        path, relative = root / where / file, f"{where}/{file.as_posix()}"
        if file.name.endswith(COMPILED_SUFFIXES):
            problems.append(f"'{relative}': only Python source is allowed in a package, not compiled modules")
        elif file.suffix == EXTENSION_SUFFIX:
            if file == PurePosixPath(PACKAGE_ENTRY):
                problems.extend(extension_problems(path, relative))
            else:
                problems.extend(_parse_problems(path, relative) or _forbidden_uses(ast.parse(path.read_bytes()), relative))
    if problems:
        return None, problems
    return ExtensionEntry(name, where, root / where / PACKAGE_ENTRY), []


def _parse_problems(path: Path, where: str) -> list[str]:
    try:
        ast.parse(path.read_bytes(), filename=where)
    except (SyntaxError, ValueError) as error:
        return [f"'{where}' is not valid Python (syntax error): {error}"]
    return []


def extension_problems(path: Path, where: str) -> list[str]:
    """Static checks of one extension entry file. Parses it; never imports or runs it."""
    try:
        tree = ast.parse(path.read_bytes(), filename=where)
    except (SyntaxError, ValueError) as error:  # ValueError: null bytes; SyntaxError covers bad encodings
        return [f"'{where}' is not valid Python (syntax error): {error}"]
    problems = []
    entries = [node for node in tree.body if getattr(node, "name", None) == ENTRY_FUNCTION]
    entry = entries[-1] if entries else None  # the last definition is the one the module ends up with
    if entry is None or not isinstance(entry, ast.FunctionDef | ast.AsyncFunctionDef):
        problems.append(f"'{where}' must define a top-level function `def extension():` (the entry convention)")
    elif isinstance(entry, ast.AsyncFunctionDef):
        problems.append(f"'{where}': `extension` must be a plain function, not async (the runner calls it synchronously)")
    else:
        arguments = entry.args
        required = len(arguments.posonlyargs) + len(arguments.args) - len(arguments.defaults)
        required += sum(1 for default in arguments.kw_defaults if default is None)
        if required > 0:
            problems.append(f"'{where}': `extension()` must take no arguments (it is called with none)")
    problems.extend(_forbidden_uses(tree, where))
    return problems


def _forbidden_uses(tree: ast.AST, where: str) -> list[str]:
    found: set[str] = set()
    forbidden = (*FORBIDDEN_NAMES, *FORBIDDEN_AGENT_NAMES)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in forbidden:
            found.add(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in forbidden:
            found.add(node.attr)
        elif isinstance(node, ast.alias) and node.name.rpartition(".")[2] in forbidden:
            found.add(node.name.rpartition(".")[2])
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "override":
            for keyword_argument in node.keywords:
                if keyword_argument.arg in FORBIDDEN_OVERRIDE_KEYWORDS:
                    found.add(f"override({keyword_argument.arg}=...)")
    return [
        f"'{where}' uses {name}, which would change the model the experiment fixed (P3)"
        if name not in FORBIDDEN_AGENT_NAMES else
        f"'{where}' uses {name}, which builds an agent or hosted tool outside HIVE's guards; declare subagents in "
        "subagents/<name>.md instead"
        for name in sorted(found)
    ]  # fmt: skip


def skill_problems(skill_dir: Path) -> list[str]:
    """deepagents' SkillsMiddleware skips a skill silently when its frontmatter lacks a name or
    a description, and warns when the name breaks the Agent Skills rules. Catch both up front."""
    where = f"skills/{skill_dir.name}"
    fields = _frontmatter_fields(_text(skill_dir / SKILL_FILE))
    problems = []
    if not fields.get("description"):
        problems.append(f"'{where}/{SKILL_FILE}' needs a non-empty 'description' in its frontmatter")
    name = fields.get("name", "")
    if name != skill_dir.name or not SKILL_NAME.match(name) or len(name) > 64:
        problems.append(
            f"'{where}/{SKILL_FILE}': frontmatter 'name' must equal the directory name '{skill_dir.name}', "
            "in lowercase letters, digits and single hyphens (at most 64 characters)"
        )
    return problems


def _frontmatter_fields(text: str) -> dict[str, str]:
    parsed = _frontmatter(text)
    return parsed[0] if parsed is not None else {}


def _frontmatter(text: str) -> tuple[dict[str, str], str] | None:
    """(top-level `key: value` lines of a leading `---` block, the body after it), or None.

    The stdlib has no YAML parser; a skill or subagent header needs only plain or quoted one-line
    values, and flow lists `[a, b]` (parsed by _flow_list). Indented lines are skipped.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    fields: dict[str, str] = {}
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return fields, "\n".join(lines[index + 1 :])
        key, separator, value = line.partition(":")
        if separator and key and not key[0].isspace():
            fields[key.strip()] = _unquote(value.strip())
    return None  # no closing marker: not frontmatter


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1].strip()
    return value


def _flow_list(value: str) -> list[str] | None:
    """`[a, "b"]` -> ["a", "b"]; None if the value is not a one-line flow list."""
    if not (value.startswith("[") and value.endswith("]")):
        return None
    inner = value[1:-1].strip()
    return [_unquote(item.strip()) for item in inner.split(",")] if inner else []


def _read_subagents(files: Mapping[str, Path]) -> tuple[tuple[SubagentDefinition, ...], dict[str, Path], list[str]]:
    problems: list[str] = []
    schemas = {name: path for name, path in files.items() if name.endswith(SCHEMA_SUFFIX)}
    subagents = []
    for file_name, path in sorted(files.items()):
        where = f"{SUBAGENTS_DIR}/{file_name}"
        if file_name in schemas:
            problems.extend(_schema_problems(path, where))
        elif not file_name.endswith(".md"):
            problems.append(f"'{where}': subagents/ holds <name>.md definitions and <name>.schema.json schemas only")
        else:
            subagent, subagent_problems = _read_subagent(path, where)
            problems += subagent_problems
            if subagent is not None:
                subagents.append(subagent)
    referenced = {subagent.response_schema for subagent in subagents}
    for name in sorted(set(schemas) - referenced):
        problems.append(f"'{SUBAGENTS_DIR}/{name}' is not the response_schema of any subagent")
    return tuple(subagents), schemas, problems


def _read_subagent(path: Path, where: str) -> tuple[SubagentDefinition | None, list[str]]:
    parsed = _frontmatter(_text(path))
    if parsed is None:
        return None, [f"'{where}' must start with a `---` frontmatter block (name, description, ...) "
                      "followed by the subagent's system prompt"]  # fmt: skip
    fields, body = parsed
    problems = []
    for key in fields:
        if key in FORBIDDEN_SUBAGENT_KEYS:
            problems.append(f"'{where}' sets '{key}', which a candidate may not set: {FORBIDDEN_SUBAGENT_KEYS[key]}")
        elif key not in SUBAGENT_KEYS:
            problems.append(f"'{where}' has unknown key '{key}' (allowed: {', '.join(SUBAGENT_KEYS)})")
    name, stem = fields.get("name", ""), Path(where).stem
    if name != stem:
        problems.append(f"'{where}': frontmatter 'name' must equal the file name '{stem}'")
    if name in RESERVED_AGENT_NAMES:
        problems.append(f"'{where}': '{name}' is the main agent's name in the trace; pick another")
    elif name == GENERAL_PURPOSE_NAME:
        problems.append(f"'{where}': '{GENERAL_PURPOSE_NAME}' is the stock subagent; configure it with the "
                        "general_purpose_* valves and prompts/general_purpose.md")  # fmt: skip
    elif not SKILL_NAME.match(name) or len(name) > 64:
        problems.append(f"'{where}': 'name' must be lowercase letters, digits and single hyphens (at most 64)")
    if not fields.get("description"):
        problems.append(f"'{where}' needs a non-empty 'description': it is how the main agent decides to delegate")
    if not body.strip():
        problems.append(f"'{where}' has an empty system prompt: write it below the frontmatter")
    lists: dict[str, tuple[str, ...] | None] = {}
    for key in SUBAGENT_LIST_KEYS:
        items = _flow_list(fields[key]) if key in fields else None
        if key in fields and (items is None or any(not item for item in items) or len(set(items)) != len(items)):
            problems.append(f"'{where}': '{key}' must be a one-line list of distinct names, like [a, b]")
            items = None
        lists[key] = tuple(items) if items is not None else None
    mode = fields.get("mode", "isolated")
    if mode not in SUBAGENT_MODES:
        problems.append(f"'{where}': mode must be one of {', '.join(SUBAGENT_MODES)}; got {mode!r}")
    if mode == "fork" and lists["skills"]:
        problems.append(f"'{where}': a fork inherits the main agent's skills and can't set 'skills' (deepagents)")
    schema = fields.get("response_schema") or None
    if problems:
        return None, problems
    return SubagentDefinition(
        name=name, description=fields["description"], system_prompt=body.strip(), tools=lists["tools"],
        skills=lists["skills"] or (), middleware=lists["middleware"] or (), mode=mode, response_schema=schema,
    ), []  # fmt: skip


def _schema_problems(path: Path, where: str) -> list[str]:
    try:
        schema = json.loads(_text(path))
    except json.JSONDecodeError as error:
        return [f"'{where}' is not valid JSON: {error}"]
    properties = schema.get("properties", {}) if isinstance(schema, dict) else None
    if not isinstance(schema, dict) or schema.get("type") != "object" or not isinstance(properties, dict):
        return [f"'{where}' must be a JSON schema object with \"type\": \"object\" (and a \"properties\" object)"]
    return []


def _read_prompts(files: Mapping[str, Path]) -> tuple[dict[str, Path], list[str]]:
    prompts, problems = {}, []
    for file_name, path in sorted(files.items()):
        where, stem = f"{PROMPTS_DIR}/{file_name}", Path(file_name).stem
        if not file_name.endswith(".md") or stem not in PROMPT_TEMPLATE_FIELDS:
            names = ", ".join(f"{name}.md" for name in PROMPT_TEMPLATE_FIELDS)
            problems.append(f"'{where}' is not a known prompt (allowed in prompts/: {names})")
            continue
        problems += _template_problems(_text(path), where, PROMPT_TEMPLATE_FIELDS[stem])
        prompts[stem] = path
    return prompts, problems


def _template_problems(text: str, where: str, fields: tuple[str, ...] | None) -> list[str]:
    """Empty text, and for a template: a missing field, or a `{...}` str.format would choke on."""
    if not text.strip():
        return [f"'{where}' is empty; delete it to keep the stock text"]
    if fields is None:
        return []
    try:
        used = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
    except ValueError as error:
        return [f"'{where}': unbalanced braces ({error}); write a literal brace as {{{{ or }}}}"]
    problems = [f"'{where}' must contain {{{name}}}" for name in fields if name not in used]
    problems += [f"'{where}' has the unknown field {{{name}}}; allowed: "
                 + ", ".join(f"{{{field_name}}}" for field_name in fields) + " (write a literal brace as {{ or }})"
                 for name in sorted(used - set(fields))]  # fmt: skip
    return problems


def _read_tool_descriptions(files: Mapping[str, Path]) -> tuple[dict[str, Path], list[str]]:
    descriptions, problems = {}, []
    for file_name, path in sorted(files.items()):
        where, tool = f"{TOOL_DESCRIPTIONS_DIR}/{file_name}", Path(file_name).stem
        if not file_name.endswith(".md"):
            problems.append(f"'{where}': tool descriptions are <tool>.md files")
            continue
        fields = TASK_DESCRIPTION_FIELDS if tool == SUBAGENT_TOOL else None
        problems += _template_problems(_text(path), where, fields)
        descriptions[tool] = path
    return descriptions, problems


def _read_memory_and_rubric(root: Path, memory: Mapping[str, Path],
                            rubric: Mapping[str, Path]) -> tuple[Path | None, Path | None, Path | None, list[str]]:  # fmt: skip
    problems = []
    for name in sorted(set(memory) - {MEMORY_FILE}):
        problems.append(f"'{MEMORY_DIR}/{name}': memory/ holds {MEMORY_FILE} only")
    for name in sorted(set(rubric) - {RUBRIC_FILE, GRADER_FILE}):
        problems.append(f"'{RUBRIC_DIR}/{name}': rubric/ holds {RUBRIC_FILE} and {GRADER_FILE} only")
    for directory, files in ((MEMORY_DIR, memory), (RUBRIC_DIR, rubric)):
        for name, path in files.items():
            if name in (MEMORY_FILE, RUBRIC_FILE, GRADER_FILE) and not _text(path).strip():
                problems.append(f"'{directory}/{name}' is empty; delete it instead")
    if GRADER_FILE in rubric and RUBRIC_FILE not in rubric:
        problems.append(f"'{RUBRIC_DIR}/{GRADER_FILE}' instructs the grader of rubric/{RUBRIC_FILE}, which is missing")
    return (root / MEMORY_DIR if MEMORY_FILE in memory else None, rubric.get(RUBRIC_FILE), rubric.get(GRADER_FILE),
            problems)  # fmt: skip


def candidate_problems(valves: Mapping[str, Any], layout: DeepAgentsLayout) -> list[str]:
    """The valve tables on their own, then everything that ties them to the candidate's files."""
    problems = valve_problems(valves)
    if problems:
        return problems
    tools = list(valves.get("tools", DEFAULT_TOOLS))
    allowed = set(tools)
    extension_names = {entry.name for entry in layout.extensions}
    skills = set(layout.skill_names)
    general_purpose = valves.get("general_purpose_subagent", False)

    def unknown(names: Any, where: str, known: set[str], kind: str) -> list[str]:
        return [f"{where} names '{name}', which is not {kind}" for name in names if name not in known]

    problems += unknown(valves.get("main", {}).get("middleware", ()), "[valves.main] middleware", extension_names,
                        "an extension in extensions/")  # fmt: skip
    problems += unknown(valves.get("general_purpose_middleware", ()), "valve 'general_purpose_middleware'",
                        extension_names, "an extension in extensions/")  # fmt: skip
    problems += unknown(valves.get("skills", {}).get("pinned", ()), "[valves.skills] pinned", skills,
                        "a skill under skills/")  # fmt: skip
    for subagent in layout.subagents:
        where = f"'{SUBAGENTS_DIR}/{subagent.name}.md'"
        if subagent.tools is not None:
            if SUBAGENT_TOOL in subagent.tools:
                problems.append(f"{where} lists '{SUBAGENT_TOOL}': subagents can't delegate further (depth 1)")
            problems += unknown([tool for tool in subagent.tools if tool != SUBAGENT_TOOL], f"{where} tools", allowed,
                                "in the 'tools' valve")  # fmt: skip
        problems += unknown(subagent.skills, f"{where} skills", skills, "a skill under skills/")
        problems += unknown(subagent.middleware, f"{where} middleware", extension_names, "an extension in extensions/")
        if subagent.response_schema is not None and subagent.response_schema not in layout.schemas:
            problems.append(f"{where} response_schema names '{subagent.response_schema}', which is not a "
                            f"{SCHEMA_SUFFIX} file in {SUBAGENTS_DIR}/")  # fmt: skip
    has_subagents = general_purpose or bool(layout.subagents)
    if SUBAGENT_TOOL in allowed and not has_subagents:
        problems.append(f"valve 'tools' lists '{SUBAGENT_TOOL}', which exists only with a subagent "
                        "(general_purpose_subagent = true or subagents/<name>.md)")  # fmt: skip
    if has_subagents and SUBAGENT_TOOL not in allowed:
        problems.append(f"subagents need '{SUBAGENT_TOOL}' in the 'tools' valve to be usable "
                        "(general_purpose_subagent = true or subagents/<name>.md)")  # fmt: skip
    for tool in sorted(layout.tool_descriptions):
        if tool not in allowed:
            problems.append(f"'{TOOL_DESCRIPTIONS_DIR}/{tool}.md' describes '{tool}', which the 'tools' valve does not list")
    return problems


# --- settings and build -----------------------------------------------------------------------


def resolve_settings(defaults: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    merged = {**DEFAULT_SETTINGS, **defaults, **overrides}
    removed = sorted(set(merged) & set(REMOVED_SETTINGS))
    if removed:
        raise ValueError("; ".join(f"'{name}' is no longer a Deep Agents setting: {REMOVED_SETTINGS[name]}"
                                   for name in removed))  # fmt: skip
    unknown = sorted(set(merged) - set(DEFAULT_SETTINGS))
    if unknown:
        raise ValueError(
            f"unknown Deep Agents adapter settings: {', '.join(unknown)} (allowed: {', '.join(DEFAULT_SETTINGS)})"
        )
    if not isinstance(merged["python_path"], str) or not merged["python_path"]:
        raise ValueError("Deep Agents setting 'python_path' (the pinned venv's interpreter) is required")
    if merged["deepagents_version"] != DEEPAGENTS_VERSION:
        raise ValueError(
            f"Deep Agents setting 'deepagents_version' is {merged['deepagents_version']!r}, but this adapter, its "
            f"runner and its extension reference were checked against {DEEPAGENTS_VERSION} only"
        )
    for name in _POSITIVE_NUMBERS:
        value = merged[name]
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ValueError(f"Deep Agents setting '{name}' must be a positive number; got {value!r}")
    grace = merged["term_grace_s"]
    if isinstance(grace, bool) or not isinstance(grace, int | float) or grace < 0:
        raise ValueError(f"Deep Agents setting 'term_grace_s' must be a number >= 0; got {grace!r}")
    for name in _POSITIVE_INTEGERS:
        value = merged[name]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"Deep Agents setting '{name}' must be a positive integer; got {value!r}")
    retries = merged["max_retries"]
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise ValueError(f"Deep Agents setting 'max_retries' must be an integer >= 0; got {retries!r}")
    turns = merged["scripted_turns_path"]
    if turns is not None and (not isinstance(turns, str) or not turns):
        raise ValueError("Deep Agents setting 'scripted_turns_path' must be a path string or unset")
    return merged


def reasoning_effort(model: ModelSpec) -> str:
    """The reasoning effort is part of the frozen model spec (P3), never a candidate valve."""
    level = DEFAULT_THINKING if model.thinking is None else model.thinking
    if level not in REASONING_EFFORTS:
        raise ValueError(f"model thinking level must be one of {', '.join(REASONING_EFFORTS)}; got {level!r}")
    return level


def check_deepagents_image_version(sandbox: DockerBackend, image: ImageSpec, pinned: str) -> None:
    """The host check, inside the image: its venv must have the pinned deepagents (P13)."""
    completed = sandbox.image_output(image, [image.executable or "python", "-I", "-c", VERSION_CHECK_CODE],
                                     VERSION_CHECK_TIMEOUT_S)  # fmt: skip
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    installed = lines[-1] if completed.returncode == 0 and lines else ""
    if installed != pinned:
        detail = installed or f"(none reported; {completed.stderr.strip()[-300:] or 'no output'})"
        raise DeepAgentsVersionMismatch(f"image {image.tag} has deepagents {detail} but {pinned} is pinned; "
                                        "rebuild it with scripts/build-images.sh deepagents")  # fmt: skip


def check_deepagents_version(python_path: str, pinned: str) -> None:
    """Ask the venv which deepagents it has. Run once per build, with the same scrubbed env as a trial."""
    try:
        completed = subprocess.run(
            [python_path, "-I", "-c", VERSION_CHECK_CODE],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=VERSION_CHECK_TIMEOUT_S,
            env=_base_environment(home=None),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DeepAgentsVersionMismatch(f"could not run '{python_path}' to check the pinned deepagents {pinned}: {error}")
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    installed = lines[-1] if completed.returncode == 0 and lines else ""
    if installed != pinned:
        detail = installed or f"(none reported; {completed.stderr.strip()[-300:] or 'no output'})"
        # A venv's bin/python is a symlink; the interpreter it points to runs without the venv.
        hint = "" if (Path(python_path).parent.parent / "pyvenv.cfg").is_file() else (
            f" ({python_path} is not inside a venv: python_path must name the venv's own bin/python, "
            "not the interpreter that symlink points to)"
        )  # fmt: skip
        raise DeepAgentsVersionMismatch(
            f"deepagents {detail} is installed at {python_path} but {pinned} is pinned; "
            f"rebuild the venv with scripts/setup-framework-venvs.sh deepagents{hint}"
        )


def _base_environment(home: Path | None) -> dict[str, str]:
    # Built from nothing (see module doc): no tracing, cloud, proxy or Python variables leak in.
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": os.environ.get("LANG", "C.UTF-8")}
    env["HOME"] = str(home) if home is not None else os.environ.get("HOME", "/")
    return env


class DeepAgentsAdapter:
    name = "deepagents"
    supports_sandbox = True  # build(..., sandbox=) and run(..., sandbox=): see the module doc

    def __init__(self, settings: Mapping[str, Any] | None = None):
        self._settings = dict(settings or {})

    def validate(self, candidate: Candidate) -> list[str]:
        try:
            problems = []
            if candidate.agent != self.name:
                problems.append(f"agent is '{candidate.agent}', expected '{self.name}'")
            layout = read_layout(candidate.root)
            problems.extend(layout.problems)
            problems.extend(candidate_problems(candidate.valves, layout))
            problems.extend(missing_reference_problems(candidate.root, (EXTENSIONS_DIR, SKILLS_DIR)))
            return problems
        except Exception as error:  # validate must never raise; an unreadable candidate is a problem
            return [f"could not inspect candidate at {candidate.root}: {error}"]

    def build(self, candidate: Candidate, model: ModelSpec, settings: Mapping[str, Any],
              sandbox: DockerBackend | None = None) -> DeepAgentsAgent:  # fmt: skip
        problems = self.validate(candidate)
        if problems:
            raise ValueError(f"candidate {candidate.id} is not a valid Deep Agents candidate: " + "; ".join(problems))
        if model.provider not in PROVIDER_CREDENTIALS:
            raise ValueError(
                f"Deep Agents adapter supports model providers {', '.join(PROVIDER_CREDENTIALS)}; got {model.provider!r}"
            )
        effort = reasoning_effort(model)
        resolved = resolve_settings(self._settings, settings)
        turns = resolved["scripted_turns_path"]
        if (model.provider == "scripted") != (turns is not None):
            raise ValueError("Deep Agents setting 'scripted_turns_path' is required with provider 'scripted' and "
                             "allowed only with it")  # fmt: skip
        # No credential is read here: with the gateway, the key never leaves it, and the legacy
        # path (no endpoint) reads it when a trial starts, so the agent object never holds it.
        image = None
        if sandbox is None:
            check_deepagents_version(resolved["python_path"], resolved["deepagents_version"])
        else:
            image = DEEPAGENTS_IMAGE
            if resolved["deepagents_version"] != image.framework_version:
                raise DeepAgentsVersionMismatch(f"deepagents {resolved['deepagents_version']} is pinned but the "
                                                f"container image {image.tag} provides {image.framework_version}")  # fmt: skip
            sandbox.check_image(image)
            check_deepagents_image_version(sandbox, image, resolved["deepagents_version"])

        layout = read_layout(candidate.root)
        harness = harness_config(layout, candidate.valves)
        return DeepAgentsAgent(
            python_path=resolved["python_path"],
            candidate_root=candidate.root,
            system_prompt=layout.system_prompt.read_text(encoding="utf-8") if layout.system_prompt else None,
            extensions=tuple((entry.name, entry.path, str(entry.file)) for entry in layout.extensions),
            skills_dir=layout.skills_dir,
            tools=tuple(harness.pop("tools")),
            general_purpose_subagent=harness["general_purpose"]["enabled"],
            model=model,
            reasoning_effort=effort,
            limits={name: resolved[name] for name in
                    ("max_model_calls", "recursion_limit", "shell_timeout_s", "provider_timeout_s", "max_retries")},
            timeout_s=float(resolved["timeout_s"]),
            term_grace_s=float(resolved["term_grace_s"]),
            scripted_turns_file=str(Path(turns).expanduser().resolve()) if turns is not None else None,
            workdir_prompt=WORKDIR_PROMPT.read_text(encoding="utf-8"),
            harness=harness,
            image=image,
        )  # fmt: skip

    def describe_valves(self) -> str:
        return VALVES_DOC.read_text(encoding="utf-8")

    def extension_spec(self) -> ExtensionSpec:
        return ExtensionSpec(
            language="python",
            suffixes=(EXTENSION_SUFFIX,),
            entry_convention=ENTRY_CONVENTION,
            framework_version=DEEPAGENTS_VERSION,
            lifecycle=LIFECYCLE,
            forbidden=FORBIDDEN_APIS,
            api_reference=EXTENSIONS_API_DOC.read_text(encoding="utf-8"),
            package_entries=(PACKAGE_ENTRY,),
            reference_dir=REFERENCE_DIR,
        )


def harness_config(layout: DeepAgentsLayout, valves: Mapping[str, Any]) -> dict[str, Any]:
    """Everything a valid candidate configures besides the system prompt, extensions and skills,
    as the runner's JSON (file texts read now, so the runner never parses candidate files)."""
    resolved = resolve_valves(valves, [entry.name for entry in layout.extensions])
    tools = resolved["tools"]

    def text(path: Path | None) -> str | None:
        return path.read_text(encoding="utf-8").strip() if path is not None else None

    subagents = [
        {
            "name": subagent.name,
            "description": subagent.description,
            "system_prompt": subagent.system_prompt,
            # Without its own list, a subagent may use every tool of the main agent but `task` (depth 1).
            "tools": list(subagent.tools) if subagent.tools is not None else [t for t in tools if t != SUBAGENT_TOOL],
            "skills": list(subagent.skills),
            "middleware": list(subagent.middleware),
            "mode": subagent.mode,
            "response_schema": (json.loads(layout.schemas[subagent.response_schema].read_text(encoding="utf-8"))
                                if subagent.response_schema is not None else None),
        }
        for subagent in layout.subagents
    ]  # fmt: skip
    rubric = None
    if layout.rubric is not None:
        rubric = {"rubric": text(layout.rubric), "grader_prompt": text(layout.grader_prompt),
                  "max_iterations": resolved["rubric_max_iterations"]}  # fmt: skip
    return {
        "tools": tools,
        "prompt_suffix": text(layout.prompt_suffix),
        "memory_dir": str(layout.memory_dir) if layout.memory_dir is not None else None,
        "prompts": {name: text(path) for name, path in sorted(layout.prompts.items())},
        "tool_descriptions": {tool: text(path) for tool, path in sorted(layout.tool_descriptions.items())},
        "main_middleware": resolved["main_middleware"],
        "general_purpose": resolved["general_purpose"],
        "subagents": subagents,
        "filesystem": resolved["filesystem"],
        "summarization": resolved["summarization"],
        "planning": resolved["planning"],
        "skills": resolved["skills"],
        "rubric": rubric,
    }


# --- one trial ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DeepAgentsAgent:
    python_path: str
    candidate_root: Path
    system_prompt: str | None
    extensions: tuple[tuple[str, str, str], ...]  # (name, candidate-relative path, absolute entry file)
    skills_dir: Path | None
    tools: tuple[str, ...]
    general_purpose_subagent: bool
    model: ModelSpec
    reasoning_effort: str
    limits: Mapping[str, int | float]
    timeout_s: float
    term_grace_s: float
    scripted_turns_file: str | None
    workdir_prompt: str
    # The rest of the candidate's configuration, JSON-ready for the run spec (harness_config).
    harness: Mapping[str, Any] = field(default_factory=dict)
    image: ImageSpec | None = None  # set only when built for containers (see the module doc)

    def __repr__(self) -> str:
        return f"DeepAgentsAgent(model={self.model.qualified!r}, candidate_root={str(self.candidate_root)!r})"

    def run(self, task: Task, workdir: Path, trace_dir: Path, endpoint: ModelEndpoint | None = None,
            sandbox: DockerTrial | None = None) -> AgentResult:  # fmt: skip
        """One trial. With `endpoint`, every model request goes to it with its per-trial token.
        With `sandbox` (an agent built for containers), the runner runs in the trial's container.

        Usage in the result is the runner's traced token count with no cost: the controller takes
        usage and cost from the gateway's ledger, which is the authority (P12).
        """
        started = time.monotonic()
        try:
            if (sandbox is None) != (self.image is None):
                built = "for containers" if self.image is not None else "for the host"
                raise ValueError(f"this agent was built {built} but run {'without' if sandbox is None else 'with'} "
                                 "a trial sandbox")  # fmt: skip
            if sandbox is not None:
                return self._run_in_container(sandbox, task, Path(workdir).resolve(), Path(trace_dir).resolve(),
                                              endpoint, started)  # fmt: skip
            return self._run(task, workdir, trace_dir, endpoint, started)
        except Exception as error:  # run never raises (Agent contract); an adapter fault is this trial's error
            return AgentResult(status="errored", final_text="", usage=Usage(), wall_clock_s=time.monotonic() - started,
                               error=f"the Deep Agents adapter failed: {type(error).__name__}: {error}",
                               error_class="agent_error")  # fmt: skip

    def _run(self, task: Task, workdir: Path, trace_dir: Path, endpoint: ModelEndpoint | None,
             started: float) -> AgentResult:  # fmt: skip
        access = self.model_access(endpoint)
        trace_dir.mkdir(parents=True, exist_ok=True)
        home = trace_dir / HOME_DIR
        home.mkdir(exist_ok=True)
        spec_path = trace_dir / RUN_SPEC_FILE
        spec_path.write_text(json.dumps(self.run_spec(task, workdir.resolve(), trace_dir), indent=2) + "\n")
        outcome = run_process_group(
            [self.python_path, "-I", str(RUNNER), str(spec_path)],
            cwd=workdir,
            env=_base_environment(home=home),
            stdin_text=json.dumps(access) + "\n",
            timeout_s=self.timeout_s,
            stdout_path=trace_dir / STDOUT_FILE,
            stderr_path=trace_dir / STDERR_FILE,
            term_grace_s=self.term_grace_s,
            extra_pgids_file=trace_dir / CHILD_PGIDS_FILE,
        )
        return interpret_runner(trace_dir, outcome, model=self.model, prices=UNPRICED,
                                wall_clock_s=time.monotonic() - started)  # fmt: skip

    def _run_in_container(self, sandbox: DockerTrial, task: Task, workdir: Path, trace_dir: Path,
                          endpoint: ModelEndpoint | None, started: float) -> AgentResult:  # fmt: skip
        assert self.image is not None
        if endpoint is None and PROVIDER_CREDENTIALS[self.model.provider] is not None:
            raise ValueError("a container run needs the model gateway's endpoint: the legacy path would put the "
                             "provider key inside the container")  # fmt: skip
        access = self.model_access(endpoint)
        trace_dir.mkdir(parents=True, exist_ok=True)
        home = trace_dir / HOME_DIR
        home.mkdir(exist_ok=True)
        spec_path = trace_dir / RUN_SPEC_FILE
        spec_path.write_text(json.dumps(self.run_spec(task, workdir, trace_dir), indent=2) + "\n")
        mounts = [Mount(workdir, writable=True), Mount(trace_dir, writable=True), Mount(self.candidate_root.resolve()),
                  Mount(RUNNER)]  # fmt: skip
        if self.scripted_turns_file is not None:
            mounts.append(Mount(Path(self.scripted_turns_file)))
        outcome = sandbox.run(ContainerRun(
            image=self.image,
            argv=(self.image.executable or "python", "-I", str(RUNNER), str(spec_path)),
            cwd=workdir,
            mounts=tuple(mounts),
            stdout_path=trace_dir / STDOUT_FILE,
            stderr_path=trace_dir / STDERR_FILE,
            timeout_s=self.timeout_s,
            env=_base_environment(home=home),
            stdin_text=json.dumps(access) + "\n",
            term_grace_s=self.term_grace_s,
        ))  # fmt: skip
        return interpret_runner(trace_dir, outcome, model=self.model, prices=UNPRICED,
                                wall_clock_s=time.monotonic() - started)  # fmt: skip

    def model_access(self, endpoint: ModelEndpoint | None) -> dict[str, Any]:
        """The stdin line's payload: the gateway endpoint, or (legacy) the provider credential.

        The legacy key is read from the controller's environment here, when the trial starts, so
        it is never kept on this object; a missing key fails the trial before anything runs.
        """
        if endpoint is not None:
            return {"endpoint": {"base_url": endpoint.base_url, "api_key": endpoint.api_key}}
        name = PROVIDER_CREDENTIALS[self.model.provider]
        if name is None:
            return {"credentials": {}}
        value = os.environ.get(name)
        if not value:
            raise ValueError(f"no model endpoint was given and {name} is not set for model provider "
                             f"{self.model.provider!r} (the legacy no-gateway path)")  # fmt: skip
        return {"credentials": {name: value}}

    def run_spec(self, task: Task, workdir: Path, trace_dir: Path) -> dict[str, Any]:
        """Everything the runner needs, as plain JSON. Never a key or token: those travel on stdin."""
        return {
            "instruction": task.instruction,
            "workdir": str(workdir),
            "trace_dir": str(trace_dir),
            "candidate_root": str(self.candidate_root),
            "system_prompt": self.system_prompt,
            # replace, not format: a workdir path may contain braces.
            "workdir_note": self.workdir_prompt.replace("{workdir}", str(workdir)),
            "extensions": [{"name": name, "path": relative, "file": file} for name, relative, file in self.extensions],
            "extensions_dir": str(self.candidate_root / EXTENSIONS_DIR),
            "skills_dir": str(self.skills_dir) if self.skills_dir is not None else None,
            "tools": list(self.tools),
            "builtin_tools": list(BUILTIN_TOOLS),  # names an extension tool must not reuse
            "general_purpose_subagent": self.general_purpose_subagent,
            **self.harness,
            "model": {"provider": self.model.provider, "id": self.model.id, "reasoning_effort": self.reasoning_effort},
            # A shell command may ask for at most the trial's whole time limit (deepagents' default is an hour).
            "limits": {**self.limits, "max_execute_timeout": math.ceil(self.timeout_s)},
            "artifacts_dir": str(trace_dir / ARTIFACTS_DIR),
            "scripted_turns_file": self.scripted_turns_file,
            "trace_file": str(trace_dir / TRACE_FILE),
            "result_file": str(trace_dir / RESULT_FILE),
            "child_pgids_file": str(trace_dir / CHILD_PGIDS_FILE),
        }
