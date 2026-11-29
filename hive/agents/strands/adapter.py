"""The Strands adapter, controller side: candidate checks, settings, and one subprocess per trial.

Strands (strands-agents) is a Python framework with 50+ dependencies, so it lives in its own
pinned venv (.venvs/strands) and this module imports only the standard library and hive.
Each trial runs `runner.py` under that venv's interpreter, as its own process group, through
hive.agents.process.run_process_group, and hive.agents.runner_protocol turns what the runner
left in the trace dir into one AgentResult. Why a subprocess, from the checked behaviour of
strands-agents 1.61.1:

- the vended shell and file_editor resolve against the process-global os.getcwd(), so the
  trial's workdir must be the process's cwd;
- candidate extensions are arbitrary Python that must never run in the controller, and their
  import side effects (sys.modules, monkeypatches) are process-global;
- Strands has no wall-clock limit and its cancel signal does not interrupt a running tool, so
  only killing the process enforces a timeout. Shell children run in sessions of their own;
  the runner lists their pgids in child_pgids.txt and run_process_group kills those too.

What the runner gets is passed explicitly: a run_spec.json naming every candidate file, a
minimal environment (PATH, LANG and a fresh HOME under the trace dir, never the controller's
HOME with its dotfiles and caches), and the model endpoint as one JSON line on stdin,
`{"endpoint": {"base_url": ..., "api_key": <per-trial token>}}`, or `{"endpoint": null}` when
the controller gives none (the offline scripted provider).

The model gateway (hive/gateway). For every real provider the controller passes a
ModelEndpoint: the gateway's loopback URL and a per-trial token. The runner points the OpenAI
client at it, so every model request is authenticated, checked against the frozen model and
effort (P3), counted and billed (P12) outside the trial process. The provider's real key stays
in the controller: it is never sent to the runner, not even when OPENAI_API_KEY is set here.
The token travels on stdin rather than in the environment, so no shell, tool or child process
inherits it and `env` in the agent's shell can't copy it into the trace.

Usage and cost. The gateway's ledger is the authority for both. This adapter reports the token
counts the runner's recording client traced (a second line of evidence the controller can
compare with the ledger) and prices nothing: cost_usd is 0 here, and the controller takes the
dollars from the ledger, priced by `[model] prices`. Strands computes no cost of its own.

Strands silently defaults to Bedrock and boto3 probes AWS metadata and credential files, so
AWS discovery is switched off here and Bedrock is disabled in the runner.

In a container (`[execution] backend = "docker"`, hive/sandbox). `build(..., sandbox=backend)`
checks the pinned image (hive.sandbox.images.STRANDS_IMAGE: present, built from this adapter's
requirements.txt) and asks the image's interpreter for its strands-agents version, the same
check as on the host; `python_path` is then unused. `run(..., sandbox=trial)` runs the same
runner and run spec in the image's venv. Mounted at their host paths: the workdir and trace dir
(read-write), and read-only the candidate root, runner.py and the script file when there is one.
The environment is the same as on the host minus PATH (the image's is used); the backend adds
the proxy variables. The provider key was never sent to the runner, so none enters the container.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from hive.agents.process import ProcessOutcome, run_process_group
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
from hive.extensions import expected_extension_files
from hive.sandbox.docker import ContainerRun, DockerBackend, DockerTrial, Mount
from hive.sandbox.images import STRANDS_IMAGE, ImageSpec
from hive.pricing import Prices

PACKAGE_DIR = Path(__file__).parent
RUNNER = PACKAGE_DIR / "runner.py"
VALVES_DOC = PACKAGE_DIR / "VALVES.md"
EXTENSIONS_API_DOC = PACKAGE_DIR / "EXTENSIONS_API.md"
EXTENSION_SPEC_FILE = PACKAGE_DIR / "extension_spec.toml"
WORKDIR_NOTE_FILE = PACKAGE_DIR / "WORKDIR_NOTE.md"
# strands-agents' own API source at the pinned version, for the overseer (ExtensionSpec.reference_dir).
REFERENCE_DIR = PACKAGE_DIR / "reference"

# --- candidate layout ---------------------------------------------------------------------

SYSTEM_PROMPT_FILE = "SYSTEM.md"
SKILLS_DIR = "skills"
SKILL_FILE = "SKILL.md"
EXTENSION_SUFFIX = ".py"
# The file that makes extensions/<name>/ one extension: a Python package with helper modules and data.
PACKAGE_ENTRY = "__init__.py"
# Declarative roles: agents/<role>/SYSTEM.md (+ agent.toml), each offered to the entry agent as a tool.
AGENTS_DIR = "agents"
ROLE_SETTINGS_FILE = "agent.toml"
# Description overrides for the vended tools: tool_descriptions/<tool>.md.
TOOL_DESCRIPTIONS_DIR = "tool_descriptions"
TOOL_DESCRIPTION_SUFFIX = ".md"
DIRECTORY_ENTRIES = (EXTENSIONS_DIR, SKILLS_DIR, AGENTS_DIR, TOOL_DESCRIPTIONS_DIR)
ALLOWED_TOP_LEVEL = {MANIFEST, "README.md", SYSTEM_PROMPT_FILE, *DIRECTORY_ENTRIES}

VALVE_NAMES = ("tools", "conversation_window", "context", "tool_execution")
# The SDK's own vended tools (strands.vended_tools) the runner can give an agent. Any other
# name in the tools valve must be a tool registered by one of the candidate's extensions.
VENDED_TOOLS = ("shell", "file_editor", "python_repl", "notebook")
DEFAULT_TOOLS = ("shell", "file_editor")

# The entry agent's label in the trace and its messages file; no role may take it.
ENTRY_LABEL = "main"
# A role's name is its tool name, its trace label and its messages file name.
ROLE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
RESERVED_ROLE_NAMES: Mapping[str, str] = {
    **{tool: "a vended tool" for tool in VENDED_TOOLS},
    "skills": "the skills tool",
    ENTRY_LABEL: "the entry agent",
}
ROLE_KEYS = ("description", "tools", "context", "preserve_context", "delegate")
# What no role may set: every agent in a run uses the experiment's model and effort (P3).
ROLE_MODEL_KEYS = ("model", "aux_model", "thinking", "reasoning_effort", "params")

# [valves.context]: Strands' conversation managers and context-manager modes, and the parameters
# each one takes. "manager" picks one; every other key must belong to it (Strands silently
# ignores a conversation manager whenever a context manager is set, agent/agent.py).
CONTEXT_MANAGERS: Mapping[str, tuple[str, ...]] = {
    "sliding_window": ("window_size", "should_truncate_results", "per_turn", "pin_first", "proactive_compression"),
    "summarizing": (
        "summary_ratio", "preserve_recent_messages", "summarization_system_prompt", "pin_first", "proactive_compression"
    ),
    "null": (),
    "auto": (),
    "agentic": (),
    "pipeline": ("strategies", "stash"),
}
DEFAULT_CONTEXT_MANAGER = "sliding_window"
# strands._context_manager.presets.STRATEGY_PRESET_NAMES at the pinned version (the drift test checks).
CONTEXT_STRATEGY_PRESETS = ("proactive_summarization", "large_tool_offloading", "overflow_protection",
                            "stale_tool_cleanup")  # fmt: skip
SUMMARY_RATIO_RANGE = (0.1, 0.8)  # Strands clamps to this range silently; HIVE says so instead

# [valves.tool_execution]
TOOL_EXECUTORS = ("concurrent", "sequential")
BACKGROUND_KEYS = ("max_concurrency", "timeout_s", "always", "never", "agentic")
DEFAULT_BACKGROUND_CONCURRENCY = 4  # Strands' default
# Background tools run on the runner's host, one process each for shell and python_repl; this
# bounds how many run at once. Above it, a candidate is changing the host load, not the harness.
MAX_BACKGROUND_CONCURRENCY = 8

# Strands' AgentSkills rules (vended_plugins/skills/skill.py), applied with strict=True in the runner.
SKILL_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
MAX_SKILL_NAME_LENGTH = 64

# Static P3 checks on extension source. The runner's model guard and the recording client
# still check at run time; this only rejects the obvious cases before any money is spent.
FORBIDDEN_MODULES = ("strands.models", "strands._middleware", "openai", "boto3", "botocore", "anthropic")
FORBIDDEN_STRANDS_NAMES = ("BedrockModel", "ModelRouter")
# Agent attributes an extension must not assign. Only an assignment through a receiver that
# names an agent counts (agent.model, event.agent.model, self._agent.model, sub_agent.model):
# a plugin's own `self.model` switches nothing, and the runtime guard checks agent.model anyway.
FORBIDDEN_ASSIGNED_ATTRIBUTES = ("model", "_model_router", "aux_model", "_aux_model")
FORBIDDEN_CALLS = ("update_config",)
# Isolation: what reaches outside the trial beyond the model gateway (raw HTTP, web fetches,
# out-of-process MCP tool servers, remote A2A agents) or keeps state beyond it (session managers,
# which a Swarm or Graph also takes). Static, like the P3 checks: a first filter. The runtime
# guard refuses an Agent's session_manager, memory_manager and storage whatever their origin.
ISOLATION_MODULES = ("strands.vended_tools.http_request", "strands.vended_tools.web_fetch",
                     "strands.vended_tools.mcp_router", "strands.vended_tools.a2a_client", "strands.tools.mcp",
                     "strands.agent.a2a_agent", "strands.multiagent.a2a", "strands.session", "mcp", "a2a")  # fmt: skip
ISOLATION_VENDED_NAMES = ("http_request", "make_http_request", "web_fetch", "make_web_fetch", "make_mcp_router",
                          "make_a2a_client")  # fmt: skip

# --- model ---------------------------------------------------------------------------------

# "scripted" replays model turns from a file (settings `script_file`). It exists for HIVE's own
# tests, so a full framework run can be driven offline; experiments use "openai".
PROVIDERS = ("openai", "scripted")
# OpenAI's reasoning_effort values for Chat Completions.
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
DEFAULT_THINKING = "low"

# --- settings ------------------------------------------------------------------------------

REQUIRED_SETTINGS = ("python_path", "strands_version")
DEFAULT_SETTINGS: Mapping[str, Any] = {
    "timeout_s": 600,
    "term_grace_s": 5.0,
    # Model turns per run (Strands' limits={"turns": N}); a run that hits it never answered.
    "max_turns": 50,
    # Total attempts per model call when it is throttled or the server fails. Strands' default is
    # 6 attempts with up to 240 s backoff, which stalls a trial for minutes on a billing failure.
    "max_model_attempts": 3,
    "script_file": None,
}
SETTING_NAMES = (*REQUIRED_SETTINGS, *DEFAULT_SETTINGS)
# Settings this adapter no longer takes, and where their job went.
RETIRED_SETTINGS: Mapping[str, str] = {
    "prices": "cost is computed once, by the model gateway, from the experiment's [model] prices; "
    "remove 'prices' from the Strands settings",
}
# interpret_runner prices the traced tokens; the ledger is the authority for dollars, so none here.
UNPRICED = Prices(input=0.0, output=0.0)
RETRY_INITIAL_DELAY_S = 1
RETRY_MAX_DELAY_S = 8

# --- subprocess ----------------------------------------------------------------------------

PASSED_ENV = ("PATH", "LANG")
HOME_DIR = "home"  # the trial's own HOME, under its trace dir
# Set for every run: no AWS metadata probe, no AWS config or credential files, no telemetry export.
PINNED_ENV: Mapping[str, str] = {
    "AWS_EC2_METADATA_DISABLED": "true",
    "AWS_CONFIG_FILE": os.devnull,
    "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
    "OTEL_SDK_DISABLED": "true",
}
RUN_SPEC_FILE = "run_spec.json"
CHILD_PGIDS_FILE = "child_pgids.txt"
MESSAGES_FILE = "messages.json"  # the entry agent's conversation
MESSAGES_DIR = "messages"  # every other agent's: messages/<label>.json
RUNNER_STDOUT_FILE = "runner.stdout.txt"
RUNNER_STDERR_FILE = "runner.stderr.txt"
VERSION_CHECK_TIMEOUT_S = 60
VERSION_CHECK_CODE = "import importlib.metadata as m; print(m.version('strands-agents'))"


class StrandsVersionMismatch(RuntimeError):
    """The venv's strands-agents is not the version the experiment pinned (P13)."""


# --- extension spec ----------------------------------------------------------------------


def load_extension_spec() -> ExtensionSpec:
    data = tomllib.loads(EXTENSION_SPEC_FILE.read_text(encoding="utf-8"))
    return ExtensionSpec(
        language=data["language"],
        suffixes=tuple(data["suffixes"]),
        entry_convention=data["entry_convention"],
        framework_version=f"{data['framework']} {data['version']}",
        lifecycle=tuple(LifecyclePoint(**point) for point in data["lifecycle"]),
        forbidden=tuple(data["forbidden"]),
        api_reference=EXTENSIONS_API_DOC.read_text(encoding="utf-8"),
        package_entries=tuple(data["package_entries"]),
        reference_dir=REFERENCE_DIR,
    )


def checked_strands_version() -> str:
    """The strands-agents version the extension spec and API reference were checked against."""
    return tomllib.loads(EXTENSION_SPEC_FILE.read_text(encoding="utf-8"))["version"]


# --- candidate checks ----------------------------------------------------------------------


@dataclass(frozen=True)
class Role:
    """One declarative role: agents/<name>/SYSTEM.md plus its optional agent.toml settings."""

    name: str
    system_prompt: Path | None
    settings: Mapping[str, Any]  # agent.toml as parsed; {} without one


@dataclass(frozen=True)
class StrandsLayout:
    """The Strands-native files of a candidate, plus anything that doesn't fit."""

    system_prompt: Path | None
    skills: tuple[Path, ...]
    roles: tuple[Role, ...]
    tool_descriptions: Mapping[str, Path]  # vended tool name -> tool_descriptions/<tool>.md
    problems: tuple[str, ...]


def read_layout(root: Path) -> StrandsLayout:
    """Classify every content file. Uses the candidate's own file list, so hashed == checked."""
    problems: list[str] = []
    skill_files: dict[str, set[str]] = {}
    packages: dict[str, set[str]] = {}  # extensions/<name>/... -> files relative to the package
    extension_files: set[str] = set()
    role_files: dict[str, set[str]] = {}
    tool_descriptions: dict[str, Path] = {}
    for relative in content_files(root):
        parts = PurePosixPath(relative.as_posix()).parts
        top = parts[0]
        where = relative.as_posix()
        if top not in ALLOWED_TOP_LEVEL:
            problems.append(f"unknown top-level entry '{top}' (allowed: {', '.join(sorted(ALLOWED_TOP_LEVEL))})")
        elif top in DIRECTORY_ENTRIES and len(parts) == 1:
            problems.append(f"'{top}' must be a directory")
        elif top not in DIRECTORY_ENTRIES and len(parts) > 1:
            problems.append(f"'{top}' must be a file, not a directory")
        elif top == EXTENSIONS_DIR:
            if len(parts) > 2:
                packages.setdefault(parts[1], set()).add("/".join(parts[2:]))
            elif relative.suffix != EXTENSION_SUFFIX:
                problems.append(f"'{where}': extensions must end in .py (or be a package directory)")
            else:
                extension_files.add(relative.stem)
                problems.extend(extension_problems(where, root / relative))
        elif top == SKILLS_DIR:
            if len(parts) == 2:
                problems.append(f"'{where}': skills/ may only contain skill directories")
            else:
                skill_files.setdefault(parts[1], set()).add("/".join(parts[2:]))
        elif top == AGENTS_DIR:
            if len(parts) == 2:
                problems.append(f"'{where}': agents/ may only contain role directories")
            elif len(parts) > 3 or parts[2] not in (SYSTEM_PROMPT_FILE, ROLE_SETTINGS_FILE):
                problems.append(f"'{where}': a role directory holds only {SYSTEM_PROMPT_FILE} and {ROLE_SETTINGS_FILE}")
            else:
                role_files.setdefault(parts[1], set()).add(parts[2])
        elif top == TOOL_DESCRIPTIONS_DIR:
            if len(parts) > 2:
                problems.append(f"'{where}': tool descriptions sit directly in tool_descriptions/")
            elif relative.suffix != TOOL_DESCRIPTION_SUFFIX:
                problems.append(f"'{where}': a tool description is a .md file named after its tool")
            else:
                tool_descriptions[relative.stem] = root / relative

    problems.extend(_package_problems(root, packages, extension_files))
    problems.extend(_tool_description_problems(tool_descriptions))
    roles = []
    for name in sorted(role_files):
        role, role_problems = _read_role(root, name, role_files[name])
        roles.append(role)
        problems.extend(role_problems)

    # Empty skill directories hold no content files, so look for them directly.
    skills_root = root / SKILLS_DIR
    if skills_root.is_dir():
        for entry in skills_root.iterdir():
            if entry.is_dir() and not entry.name.startswith(".") and entry.name not in skill_files:
                skill_files[entry.name] = set()
    skills = []
    for name in sorted(skill_files):
        if SKILL_FILE not in skill_files[name]:
            problems.append(f"'skills/{name}' has no {SKILL_FILE}")
            continue
        skills.append(skills_root / name)
        problems.extend(skill_problems(skills_root / name))

    system_prompt = root / SYSTEM_PROMPT_FILE
    if system_prompt.is_file() and not system_prompt.read_text(encoding="utf-8", errors="replace").strip():
        problems.append(f"{SYSTEM_PROMPT_FILE} is empty; delete it to run without a candidate system prompt")
    return StrandsLayout(
        system_prompt=system_prompt if system_prompt.is_file() else None,
        skills=tuple(skills),
        roles=tuple(roles),
        tool_descriptions=tool_descriptions,
        problems=tuple(problems),
    )


def _package_problems(root: Path, packages: Mapping[str, set[str]], extension_files: set[str]) -> list[str]:
    """Each extensions/<name>/ is one extension: its __init__.py is the entry, every other .py a helper."""
    problems = []
    for name in sorted(packages):
        where = f"{EXTENSIONS_DIR}/{name}"
        if name in extension_files:
            problems.append(f"'{name}' is both {where}.py and the package {where}/; an extension is one or the other")
        if PACKAGE_ENTRY not in packages[name]:
            problems.append(f"'{where}' is a directory without {PACKAGE_ENTRY}: a package extension needs "
                            f"{where}/{PACKAGE_ENTRY}")  # fmt: skip
            continue
        for inner in sorted(packages[name]):
            if inner.endswith(EXTENSION_SUFFIX):
                problems.extend(extension_problems(f"{where}/{inner}", root / where / inner, entry=inner == PACKAGE_ENTRY))
    return problems


def _tool_description_problems(tool_descriptions: Mapping[str, Path]) -> list[str]:
    problems = []
    for tool, path in sorted(tool_descriptions.items()):
        where = f"{TOOL_DESCRIPTIONS_DIR}/{path.name}"
        if tool not in VENDED_TOOLS:
            problems.append(f"'{where}': only the vended tools ({', '.join(VENDED_TOOLS)}) take a description "
                            "override; an extension's tool takes its description from its own code")  # fmt: skip
        elif not path.read_text(encoding="utf-8", errors="replace").strip():
            problems.append(f"'{where}' is empty; delete it to keep the tool's own description")
    return problems


def _read_role(root: Path, name: str, files: set[str]) -> tuple[Role, list[str]]:
    where = f"{AGENTS_DIR}/{name}"
    problems = []
    if not ROLE_NAME.match(name):
        problems.append(f"'{where}': role names are 1-64 lowercase letters, digits and underscores, starting "
                        "with a letter (the name is the entry agent's tool name)")  # fmt: skip
    elif name in RESERVED_ROLE_NAMES:
        problems.append(f"'{where}': the name '{name}' is taken by {RESERVED_ROLE_NAMES[name]}")
    system_prompt = root / where / SYSTEM_PROMPT_FILE
    if SYSTEM_PROMPT_FILE not in files:
        problems.append(f"'{where}' has no {SYSTEM_PROMPT_FILE}: every role needs its own system prompt")
    elif not system_prompt.read_text(encoding="utf-8", errors="replace").strip():
        problems.append(f"'{where}/{SYSTEM_PROMPT_FILE}' is empty")
    settings: dict[str, Any] = {}
    if ROLE_SETTINGS_FILE in files:
        try:
            settings = tomllib.loads((root / where / ROLE_SETTINGS_FILE).read_text(encoding="utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
            problems.append(f"'{where}/{ROLE_SETTINGS_FILE}' is not valid TOML: {error}")
        problems.extend(role_settings_problems(f"{where}/{ROLE_SETTINGS_FILE}", settings))
    role = Role(name=name, system_prompt=system_prompt if SYSTEM_PROMPT_FILE in files else None, settings=settings)
    return role, problems


def role_settings_problems(where: str, settings: Mapping[str, Any]) -> list[str]:
    problems = []
    for key in settings:
        if key in ROLE_MODEL_KEYS:
            problems.append(f"'{where}': '{key}' is fixed by the experiment (P3); every role uses the experiment's model")
        elif key not in ROLE_KEYS:
            problems.append(f"'{where}': unknown key '{key}' (allowed: {', '.join(ROLE_KEYS)})")
    if "description" in settings and (not isinstance(settings["description"], str) or not settings["description"].strip()):
        problems.append(f"'{where}': 'description' must be a non-empty string")
    if "tools" in settings:
        problems.extend(_tool_names_problems(f"'{where}': 'tools'", settings["tools"]))
    for key in ("preserve_context", "delegate"):
        if key in settings and not isinstance(settings[key], bool):
            problems.append(f"'{where}': '{key}' must be true or false; got {settings[key]!r}")
    if "context" in settings:
        problems.extend(context_problems(f"'{where}' [context]", settings["context"]))
    return problems


def extension_problems(where: str, path: Path, entry: bool = True) -> list[str]:
    """Static checks of one extension module. Parses it with ast; never imports or runs it.

    `entry` is false for a package's helper modules, which need no extension()."""
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [f"'{where}' is not valid UTF-8"]
    try:
        tree = ast.parse(source, filename=where)
    except SyntaxError as error:
        return [f"'{where}': syntax error at line {error.lineno}: {error.msg}"]

    problems = _entry_problems(where, tree) if entry else []
    problems.extend(f"'{where}' {finding}: an extension must not switch the model or provider (P3)"
                    for finding in _forbidden_uses(tree))  # fmt: skip
    problems.extend(f"'{where}' {finding}: an extension must not reach outside the trial (isolation)"
                    for finding in _isolation_uses(tree))  # fmt: skip
    return problems


def _entry_problems(where: str, tree: ast.Module) -> list[str]:
    entries = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == "extension"
    ]
    if not entries:
        return [f"'{where}' must define a top-level function extension() returning a strands.plugins.Plugin"]
    if isinstance(entries[-1], ast.AsyncFunctionDef):
        return [f"'{where}': extension() must not be async"]
    if _required_arguments(entries[-1].args):
        return [f"'{where}': extension() must take no arguments"]
    return []


def _required_arguments(arguments: ast.arguments) -> int:
    positional = len(arguments.posonlyargs) + len(arguments.args) - len(arguments.defaults)
    keyword_only = sum(1 for default in arguments.kw_defaults if default is None)
    return positional + keyword_only


def _forbidden_uses(tree: ast.AST) -> list[str]:
    def forbidden_module(name: str) -> bool:
        return any(name == module or name.startswith(module + ".") for module in FORBIDDEN_MODULES)

    findings = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            findings += [f"line {line}: importing {alias.name}" for alias in node.names if forbidden_module(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if forbidden_module(node.module):
                findings.append(f"line {line}: importing from {node.module}")
            elif node.module == "strands":
                findings += [f"line {line}: importing strands.{alias.name}" for alias in node.names
                             if alias.name in FORBIDDEN_STRANDS_NAMES or alias.name == "models"]  # fmt: skip
        elif isinstance(node, ast.Assign | ast.AugAssign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for element in ast.walk(target):
                    if (isinstance(element, ast.Attribute) and element.attr in FORBIDDEN_ASSIGNED_ATTRIBUTES
                            and _names_an_agent(element.value)):  # fmt: skip
                        findings.append(f"line {line}: assigning .{element.attr} of an agent")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
            findings.append(f"line {line}: calling .{node.func.attr}()")
    return findings


def _isolation_uses(tree: ast.AST) -> list[str]:
    def outside(name: str) -> bool:
        return any(name == module or name.startswith(module + ".") for module in ISOLATION_MODULES)

    findings = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.Import):
            findings += [f"line {line}: importing {alias.name}" for alias in node.names if outside(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if outside(node.module):
                findings.append(f"line {line}: importing from {node.module}")
            elif node.module == "strands.vended_tools":
                findings += [f"line {line}: importing strands.vended_tools.{alias.name}" for alias in node.names
                             if alias.name in ISOLATION_VENDED_NAMES]  # fmt: skip
    return findings


def _names_an_agent(receiver: ast.expr) -> bool:
    """Whether `receiver` reads as an agent: a name or attribute like agent, sub_agent, event.agent."""
    if isinstance(receiver, ast.Name):
        name = receiver.id
    elif isinstance(receiver, ast.Attribute):
        name = receiver.attr
    else:
        return False
    return name.lstrip("_").lower().endswith("agent")


def skill_problems(skill_dir: Path) -> list[str]:
    """AgentSkills in strict mode refuses these at load time; catch them before paying for a run."""
    where = f"skills/{skill_dir.name}"
    problems = []
    name = skill_dir.name
    if len(name) > MAX_SKILL_NAME_LENGTH or not SKILL_NAME.match(name) or "--" in name:
        problems.append(f"'{where}': skill names must be 1-64 lowercase letters, digits and single hyphens")
    frontmatter = parse_frontmatter((skill_dir / SKILL_FILE).read_text(encoding="utf-8", errors="replace"))
    if frontmatter is None:
        return [*problems, f"'{where}/{SKILL_FILE}' must start with a '---' frontmatter block"]
    declared = frontmatter.get("name", "")
    if not declared:
        problems.append(f"'{where}/{SKILL_FILE}' has no 'name' in its frontmatter")
    elif declared != name:
        problems.append(f"'{where}/{SKILL_FILE}': name '{declared}' must equal its directory name '{name}'")
    if not frontmatter.get("description", ""):
        problems.append(f"'{where}/{SKILL_FILE}' has no 'description' in its frontmatter")
    return problems


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """Top-level `key: value` lines of a `---` frontmatter block; None when there is none.

    The stdlib has no YAML parser. Skill headers only need `name` and `description`, so this
    reads plain and quoted scalars; the runner's strict Skill.from_file is the full check.
    """
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return None
    end = normalized.find("\n---", 3)
    if end == -1:
        return None
    fields = {}
    for line in normalized[4:end].split("\n"):
        if not line or line[0] in " \t#" or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        fields[key.strip()] = value.strip()
    return fields


def valve_problems(valves: Mapping[str, Any]) -> list[str]:
    problems = [f"unknown valve '{name}' (allowed: {', '.join(VALVE_NAMES)})" for name in valves if name not in VALVE_NAMES]
    problems.extend(_tool_names_problems("valve 'tools'", valves.get("tools", list(DEFAULT_TOOLS))))
    if "conversation_window" in valves:
        window = valves["conversation_window"]
        if isinstance(window, bool) or not isinstance(window, int) or window < 1:
            problems.append(f"valve 'conversation_window' must be an integer >= 1; got {window!r}")
        if "context" in valves:
            problems.append("valve 'conversation_window' is the old name for [valves.context] window_size; "
                            "set one or the other, not both")  # fmt: skip
    if "context" in valves:
        problems.extend(context_problems("[valves.context]", valves["context"]))
    if "tool_execution" in valves:
        problems.extend(tool_execution_problems(valves["tool_execution"]))
    return problems


def usage_problems(valves: Mapping[str, Any], layout: StrandsLayout) -> list[str]:
    """Cross-file rules: what roles may call, and which tools a description override may target."""
    problems = []
    role_names = {role.name for role in layout.roles}
    for role in layout.roles:
        for tool in role.settings.get("tools", []) if isinstance(role.settings.get("tools"), list) else []:
            if tool in role_names:
                problems.append(f"'{AGENTS_DIR}/{role.name}/{ROLE_SETTINGS_FILE}': tools may not name the role "
                                f"'{tool}': roles are tools of the entry agent only")  # fmt: skip
    used = set(_listed_tools(valves.get("tools", list(DEFAULT_TOOLS))))
    for role in layout.roles:
        used.update(_listed_tools(role.settings.get("tools", list(DEFAULT_TOOLS))))
    for tool in sorted(layout.tool_descriptions):
        if tool in VENDED_TOOLS and tool not in used:
            problems.append(f"'{TOOL_DESCRIPTIONS_DIR}/{tool}{TOOL_DESCRIPTION_SUFFIX}': no agent uses '{tool}' "
                            "(add it to the tools valve or a role's tools)")  # fmt: skip
    return problems


def _listed_tools(tools: Any) -> list[str]:
    return [tool for tool in tools if isinstance(tool, str)] if isinstance(tools, list) else []


def _tool_names_problems(where: str, tools: Any) -> list[str]:
    if not isinstance(tools, list):
        return [f"{where} must be a list of tool names; got {tools!r}"]
    return [f"{where} has an invalid tool name {tool!r}" for tool in tools
            if not isinstance(tool, str) or not tool.strip() or tool != tool.strip()]  # fmt: skip


def _is_int(value: Any, minimum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def context_problems(where: str, table: Any) -> list[str]:
    """[valves.context] (or a role's [context]): one manager kind and only that kind's parameters."""
    if not isinstance(table, Mapping):
        return [f"{where} must be a table; got {table!r}"]
    manager = table.get("manager", DEFAULT_CONTEXT_MANAGER)
    if manager not in CONTEXT_MANAGERS:
        return [f"{where} manager must be one of {', '.join(CONTEXT_MANAGERS)}; got {manager!r}"]
    allowed = CONTEXT_MANAGERS[manager]
    problems = [f"{where} key '{key}' does not apply to manager '{manager}' (its keys: {', '.join(allowed) or 'none'})"
                for key in table if key != "manager" and key not in allowed]  # fmt: skip

    def check(key: str, ok: bool, expected: str) -> None:
        if key in table and key in allowed and not ok:
            problems.append(f"{where} '{key}' must be {expected}; got {table[key]!r}")

    value = table.get
    check("window_size", _is_int(value("window_size"), 0), "an integer >= 0")
    check("should_truncate_results", isinstance(value("should_truncate_results"), bool), "true or false")
    per_turn = value("per_turn")
    check("per_turn", isinstance(per_turn, bool) or _is_int(per_turn, 1), "true, false or an integer >= 1")
    check("pin_first", _is_int(value("pin_first"), 0), "an integer >= 0")
    proactive = value("proactive_compression")
    check("proactive_compression", isinstance(proactive, bool) or (_is_number(proactive) and 0 < proactive <= 1),
          "true, false or a threshold in (0, 1]")  # fmt: skip
    ratio = value("summary_ratio")
    low, high = SUMMARY_RATIO_RANGE
    check("summary_ratio", _is_number(ratio) and low <= ratio <= high, f"a number in [{low}, {high}]")
    check("preserve_recent_messages", _is_int(value("preserve_recent_messages"), 0), "an integer >= 0")
    prompt = value("summarization_system_prompt")
    check("summarization_system_prompt", isinstance(prompt, str) and bool(prompt.strip()), "a non-empty string")
    strategies = value("strategies")
    check("strategies", isinstance(strategies, list) and bool(strategies) and len(set(map(str, strategies))) == len(strategies)
          and all(name in CONTEXT_STRATEGY_PRESETS for name in strategies),
          f"a non-empty list of distinct presets from {', '.join(CONTEXT_STRATEGY_PRESETS)}")  # fmt: skip
    if manager == "pipeline" and "strategies" not in table:
        problems.append(f"{where} manager 'pipeline' needs 'strategies'")
    check("stash", isinstance(value("stash"), bool), "true or false")
    return problems


def tool_execution_problems(table: Any) -> list[str]:
    where = "[valves.tool_execution]"
    if not isinstance(table, Mapping):
        return [f"{where} must be a table; got {table!r}"]
    problems = [f"{where} unknown key '{key}' (allowed: executor, background)" for key in table
                if key not in ("executor", "background")]  # fmt: skip
    if "executor" in table and table["executor"] not in TOOL_EXECUTORS:
        problems.append(f"{where} executor must be one of {', '.join(TOOL_EXECUTORS)}; got {table['executor']!r}")
    background = table.get("background", {})
    if not isinstance(background, Mapping):
        return [*problems, f"{where} background must be a table; got {background!r}"]
    where = "[valves.tool_execution.background]"
    for key in background:
        if key == "wait_for_completion":
            problems.append(f"{where} wait_for_completion is locked to true: a run must not end while its tools "
                            "still run (run settings)")  # fmt: skip
        elif key not in BACKGROUND_KEYS:
            problems.append(f"{where} unknown key '{key}' (allowed: {', '.join(BACKGROUND_KEYS)})")
    if "max_concurrency" in background:
        concurrency = background["max_concurrency"]
        if not _is_int(concurrency, 1) or concurrency > MAX_BACKGROUND_CONCURRENCY:
            problems.append(f"{where} max_concurrency must be an integer from 1 to {MAX_BACKGROUND_CONCURRENCY}; "
                            f"got {concurrency!r}")  # fmt: skip
    if "timeout_s" in background and not (_is_number(background["timeout_s"]) and background["timeout_s"] > 0):
        problems.append(f"{where} timeout_s must be a number > 0; got {background['timeout_s']!r}")
    for key in ("always", "never", "agentic"):
        if key in background:
            problems.extend(_tool_names_problems(f"{where} {key}", background[key]))
    return problems


def normalized_context(table: Mapping[str, Any] | None, conversation_window: int | None = None) -> dict[str, Any]:
    """What the runner builds a context manager from: the manager kind plus the parameters given."""
    if table is not None:
        return {"manager": table.get("manager", DEFAULT_CONTEXT_MANAGER),
                **{key: value for key, value in table.items() if key != "manager"}}  # fmt: skip
    if conversation_window is not None:
        return {"manager": "sliding_window", "window_size": conversation_window}
    return {"manager": DEFAULT_CONTEXT_MANAGER}


def normalized_tool_execution(table: Mapping[str, Any] | None, trial_timeout_s: float) -> dict[str, Any]:
    """The executor, and background tasks (None: off). A background task never outlives the trial."""
    table = table or {}
    background = table.get("background")
    if background is not None:
        timeout = min(float(background.get("timeout_s", trial_timeout_s)), trial_timeout_s)
        background = {
            "max_concurrency": background.get("max_concurrency", DEFAULT_BACKGROUND_CONCURRENCY),
            "timeout_s": int(timeout) if timeout.is_integer() else timeout,
            "always": list(background.get("always", [])),
            "never": list(background.get("never", [])),
            "agentic": list(background["agentic"]) if "agentic" in background else None,  # None: Strands' "*"
        }
    return {"executor": table.get("executor", "concurrent"), "background": background}


# --- settings and model --------------------------------------------------------------------


@dataclass(frozen=True)
class StrandsSettings:
    python_path: str
    strands_version: str
    timeout_s: float
    term_grace_s: float
    max_turns: int
    max_model_attempts: int
    script_file: str | None


def resolve_settings(defaults: Mapping[str, Any], overrides: Mapping[str, Any]) -> StrandsSettings:
    merged = {**DEFAULT_SETTINGS, **defaults, **overrides}
    retired = [f"'{name}': {reason}" for name, reason in RETIRED_SETTINGS.items() if name in merged]
    if retired:
        raise ValueError("retired Strands adapter settings: " + "; ".join(retired))
    unknown = sorted(set(merged) - set(SETTING_NAMES))
    if unknown:
        raise ValueError(f"unknown Strands adapter settings: {', '.join(unknown)} (allowed: {', '.join(SETTING_NAMES)})")
    missing = [name for name in REQUIRED_SETTINGS if name not in merged]
    if missing:
        raise ValueError(f"Strands adapter settings must include {', '.join(missing)}")
    for name in ("python_path", "strands_version"):
        if not isinstance(merged[name], str) or not merged[name].strip():
            raise ValueError(f"Strands setting '{name}' must be a non-empty string")

    def number(name: str, minimum: float, exclusive: bool) -> float:
        value = merged[name]
        too_small = value <= minimum if exclusive else value < minimum
        if isinstance(value, bool) or not isinstance(value, int | float) or too_small:
            bound = f"{'>' if exclusive else '>='} {minimum:g}"
            raise ValueError(f"Strands setting '{name}' must be a number {bound}; got {value!r}")
        return float(value)

    def count(name: str) -> int:
        value = merged[name]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"Strands setting '{name}' must be an integer >= 1; got {value!r}")
        return value

    script_file = merged["script_file"]
    if script_file is not None and (not isinstance(script_file, str) or not script_file):
        raise ValueError("Strands setting 'script_file' must be a path")
    return StrandsSettings(
        python_path=merged["python_path"],
        strands_version=merged["strands_version"],
        timeout_s=number("timeout_s", 0, exclusive=True),
        term_grace_s=number("term_grace_s", 0, exclusive=False),
        max_turns=count("max_turns"),
        max_model_attempts=count("max_model_attempts"),
        script_file=script_file,
    )


def model_config(model: ModelSpec, script_file: str | None) -> dict[str, Any]:
    """What the runner needs to build the model. The model is fixed by the experiment (P3)."""
    if model.provider not in PROVIDERS:
        raise ValueError(f"the Strands adapter supports model providers {', '.join(PROVIDERS)}; got {model.provider!r}")
    if model.provider == "scripted":
        if script_file is None:
            raise ValueError("the scripted provider needs a script_file setting with the model turns to replay")
        if not Path(script_file).is_file():
            raise ValueError(f"Strands setting 'script_file' names no file: {script_file}")
        return {"provider": "scripted", "id": model.id, "reasoning_effort": None}
    if script_file is not None:
        raise ValueError("Strands setting 'script_file' is only for the test-only scripted provider")
    effort = DEFAULT_THINKING if model.thinking is None else model.thinking
    if effort not in REASONING_EFFORTS:
        raise ValueError(f"model thinking level must be one of {', '.join(REASONING_EFFORTS)}; got {effort!r}")
    return {"provider": model.provider, "id": model.id, "reasoning_effort": effort}


def subprocess_env(source: Mapping[str, str], home: Path | None) -> dict[str, str]:
    """The trial's whole environment, built explicitly: nothing else from the controller leaks in.

    HOME is `home` (a trial's own dir under its trace dir), never the controller's; with None
    there is no HOME at all. It never holds a key or token; the endpoint goes on stdin."""
    env = {name: source[name] for name in PASSED_ENV if name in source}
    if home is not None:
        env["HOME"] = str(home)
    env.update(PINNED_ENV)
    return env


def endpoint_input(endpoint: ModelEndpoint | None) -> str:
    """The runner's stdin: one JSON line, {"endpoint": {"base_url", "api_key"}} or {"endpoint": null}.

    Only the endpoint the controller gave: never a key from this process's environment."""
    payload = None if endpoint is None else {"base_url": endpoint.base_url, "api_key": endpoint.api_key}
    return json.dumps({"endpoint": payload}) + "\n"


def check_strands_version(python_path: str, pinned: str) -> None:
    try:
        completed = subprocess.run(
            [python_path, "-I", "-c", VERSION_CHECK_CODE],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=subprocess_env(os.environ, home=None),
            timeout=VERSION_CHECK_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        message = f"could not run {python_path} to check the pinned strands-agents {pinned}: {error}"
        raise StrandsVersionMismatch(message) from error
    if completed.returncode != 0:
        detail = completed.stderr.strip().splitlines()[-1:] or ["no output"]
        raise StrandsVersionMismatch(f"strands-agents is not importable with {python_path}: {detail[0]}")
    installed = completed.stdout.strip()
    if installed != pinned:
        raise StrandsVersionMismatch(f"strands-agents {installed or '(none reported)'} is installed but {pinned} is pinned")


def check_strands_image_version(sandbox: DockerBackend, image: ImageSpec, pinned: str) -> None:
    """The host check, inside the image: its venv must have the pinned strands-agents (P13)."""
    completed = sandbox.image_output(image, [image.executable or "python", "-I", "-c", VERSION_CHECK_CODE],
                                     VERSION_CHECK_TIMEOUT_S)  # fmt: skip
    if completed.returncode != 0:
        detail = completed.stderr.strip().splitlines()[-1:] or ["no output"]
        raise StrandsVersionMismatch(f"strands-agents is not importable in image {image.tag}: {detail[0]}")
    installed = completed.stdout.strip()
    if installed != pinned:
        raise StrandsVersionMismatch(f"image {image.tag} has strands-agents {installed or '(none reported)'} but "
                                     f"{pinned} is pinned; rebuild it with scripts/build-images.sh strands")  # fmt: skip


# --- the adapter ---------------------------------------------------------------------------


class StrandsAdapter:
    name = "strands"
    supports_sandbox = True  # build(..., sandbox=) and run(..., sandbox=): see the module doc

    def __init__(self, settings: Mapping[str, Any] | None = None):
        self._settings = dict(settings or {})

    def validate(self, candidate: Candidate) -> list[str]:
        try:
            problems = []
            if candidate.agent != self.name:
                problems.append(f"agent is '{candidate.agent}', expected '{self.name}'")
            problems.extend(valve_problems(candidate.valves))
            layout = read_layout(candidate.root)
            problems.extend(layout.problems)
            problems.extend(usage_problems(candidate.valves, layout))
            problems.extend(missing_reference_problems(candidate.root, (EXTENSIONS_DIR, SKILLS_DIR)))
            return problems
        except Exception as error:  # validate must never raise; an unreadable candidate is a problem
            return [f"could not inspect candidate at {candidate.root}: {error}"]

    def build(self, candidate: Candidate, model: ModelSpec, settings: Mapping[str, Any],
              sandbox: DockerBackend | None = None) -> StrandsAgent:  # fmt: skip
        problems = self.validate(candidate)
        if problems:
            raise ValueError(f"candidate {candidate.id} is not a valid Strands candidate: " + "; ".join(problems))
        resolved = resolve_settings(self._settings, settings)
        config = model_config(model, resolved.script_file)
        checked = checked_strands_version()
        if resolved.strands_version != checked:
            # The overseer's extension guide describes the checked version; it would mislead for another.
            raise StrandsVersionMismatch(
                f"strands_version {resolved.strands_version} is pinned, but this adapter's extension spec and API "
                f"reference were checked against {checked}; re-check them before changing the pin"
            )
        image = None
        if sandbox is None:
            check_strands_version(resolved.python_path, resolved.strands_version)
        else:
            image = STRANDS_IMAGE
            if resolved.strands_version != image.framework_version:
                raise StrandsVersionMismatch(f"strands_version {resolved.strands_version} is pinned but the container "
                                             f"image {image.tag} provides {image.framework_version}")  # fmt: skip
            sandbox.check_image(image)
            check_strands_image_version(sandbox, image, resolved.strands_version)

        layout = read_layout(candidate.root)
        system_prompt = layout.system_prompt.read_text(encoding="utf-8") if layout.system_prompt else None
        extensions = tuple(
            (relative, str(candidate.root / relative))
            for relative in expected_extension_files(candidate, self.extension_spec())
        )
        valves = candidate.valves
        context = normalized_context(valves.get("context"), valves.get("conversation_window"))
        roles = tuple(
            {
                "name": role.name,
                "system_prompt": role.system_prompt.read_text(encoding="utf-8") if role.system_prompt else "",
                "description": role.settings.get("description"),
                "tools": list(role.settings.get("tools", DEFAULT_TOOLS)),
                "context": normalized_context(role.settings["context"]) if "context" in role.settings else context,
                "preserve_context": role.settings.get("preserve_context", False),
                "delegate": role.settings.get("delegate", False),
            }
            for role in layout.roles
        )
        return StrandsAgent(
            python_path=resolved.python_path,
            timeout_s=resolved.timeout_s,
            term_grace_s=resolved.term_grace_s,
            model=model,
            model_config=config,
            script_file=str(Path(resolved.script_file).resolve()) if resolved.script_file else None,
            candidate_root=str(candidate.root),
            system_prompt=system_prompt,
            extensions=extensions,
            skills=tuple(str(skill) for skill in layout.skills),
            tools=tuple(valves.get("tools", list(DEFAULT_TOOLS))),
            context=context,
            tool_execution=normalized_tool_execution(valves.get("tool_execution"), resolved.timeout_s),
            tool_descriptions={
                tool: path.read_text(encoding="utf-8").strip() for tool, path in sorted(layout.tool_descriptions.items())
            },
            roles=roles,
            max_turns=resolved.max_turns,
            max_model_attempts=resolved.max_model_attempts,
            image=image,
        )

    def describe_valves(self) -> str:
        return VALVES_DOC.read_text(encoding="utf-8")

    def extension_spec(self) -> ExtensionSpec:
        return load_extension_spec()


@dataclass(frozen=True)
class StrandsAgent:
    python_path: str
    timeout_s: float
    term_grace_s: float
    model: ModelSpec  # what every provider response must report (P3)
    model_config: Mapping[str, Any]
    script_file: str | None
    candidate_root: str
    system_prompt: str | None  # SYSTEM.md, or None
    extensions: tuple[tuple[str, str], ...]  # (candidate-relative path, absolute file or package directory)
    skills: tuple[str, ...]
    tools: tuple[str, ...]
    context: Mapping[str, Any]  # [valves.context], normalized
    tool_execution: Mapping[str, Any]  # [valves.tool_execution], normalized
    tool_descriptions: Mapping[str, str]  # vended tool -> its description override
    roles: tuple[Mapping[str, Any], ...]  # agents/<role>/, each offered to the entry agent as a tool
    max_turns: int
    max_model_attempts: int
    image: ImageSpec | None = None  # set only when built for containers (see the module doc)

    def run(self, task: Task, workdir: Path, trace_dir: Path, endpoint: ModelEndpoint | None = None,
            sandbox: DockerTrial | None = None) -> AgentResult:  # fmt: skip
        """One trial in its own runner process. With `endpoint` (every real provider), all model
        traffic goes to it with its per-trial token; an openai run without one fails in the
        runner as provider_error, since there is no key to fall back on. With `sandbox` (an
        agent built for containers), the runner runs in the trial's container."""
        workdir = Path(workdir).resolve()
        trace_dir = Path(trace_dir).resolve()
        started = time.monotonic()
        if (sandbox is None) != (self.image is None):
            built = "for containers" if self.image is not None else "for the host"
            message = f"this agent was built {built} but run {'without' if sandbox is None else 'with'} a trial sandbox"
            return AgentResult(status="errored", final_text="", usage=Usage(), wall_clock_s=0.0, error=message,
                               error_class="agent_error")  # fmt: skip
        try:
            trace_dir.mkdir(parents=True, exist_ok=True)
            # A file left by an earlier run in this dir would be read as this run's result.
            for name in (RESULT_FILE, TRACE_FILE, CHILD_PGIDS_FILE, MESSAGES_FILE):
                (trace_dir / name).unlink(missing_ok=True)
            shutil.rmtree(trace_dir / MESSAGES_DIR, ignore_errors=True)
            home = trace_dir / HOME_DIR
            home.mkdir(exist_ok=True)
            spec_path = trace_dir / RUN_SPEC_FILE
            spec_path.write_text(json.dumps(self.run_spec(task, workdir, trace_dir), indent=2), encoding="utf-8")
            if sandbox is not None:
                outcome = self._run_in_container(sandbox, workdir, trace_dir, spec_path, home, endpoint)
            else:
                outcome = run_process_group(
                    [self.python_path, "-I", str(RUNNER), str(spec_path)],
                    cwd=workdir,
                    env=subprocess_env(os.environ, home=home),
                    stdin_text=endpoint_input(endpoint),
                    timeout_s=self.timeout_s,
                    stdout_path=trace_dir / RUNNER_STDOUT_FILE,
                    stderr_path=trace_dir / RUNNER_STDERR_FILE,
                    term_grace_s=self.term_grace_s,
                    extra_pgids_file=trace_dir / CHILD_PGIDS_FILE,
                )
        except OSError as error:  # the trace dir could not be written; the runner never ran
            outcome = ProcessOutcome(b"", b"", None, False, error)
        # Token counts from the runner's trace; dollars are the gateway ledger's (module doc).
        return interpret_runner(
            trace_dir, outcome, model=self.model, prices=UNPRICED, wall_clock_s=time.monotonic() - started
        )

    def _run_in_container(self, sandbox: DockerTrial, workdir: Path, trace_dir: Path, spec_path: Path, home: Path,
                          endpoint: ModelEndpoint | None) -> ProcessOutcome:  # fmt: skip
        assert self.image is not None
        runner = RUNNER.resolve()  # mounts appear at resolved host paths
        mounts = [Mount(workdir, writable=True), Mount(trace_dir, writable=True), Mount(Path(self.candidate_root)),
                  Mount(runner)]  # fmt: skip
        if self.script_file is not None:
            mounts.append(Mount(Path(self.script_file)))
        return sandbox.run(ContainerRun(
            image=self.image,
            argv=(self.image.executable or "python", "-I", str(runner), str(spec_path)),
            cwd=workdir,
            mounts=tuple(mounts),
            stdout_path=trace_dir / RUNNER_STDOUT_FILE,
            stderr_path=trace_dir / RUNNER_STDERR_FILE,
            timeout_s=self.timeout_s,
            env=subprocess_env(os.environ, home=home),
            stdin_text=endpoint_input(endpoint),
            term_grace_s=self.term_grace_s,
        ))  # fmt: skip

    def run_spec(self, task: Task, workdir: Path, trace_dir: Path) -> dict[str, Any]:
        """Everything the runner needs, explicitly. Never holds the endpoint's token (that goes on stdin)."""
        note = WORKDIR_NOTE_FILE.read_text(encoding="utf-8").strip().replace("{workdir}", str(workdir))

        def with_note(prompt: str | None) -> str:
            return f"{prompt.rstrip()}\n\n{note}" if prompt else note

        return {
            "instruction": task.instruction,
            "workdir": str(workdir),
            "trace_dir": str(trace_dir),
            "candidate_root": self.candidate_root,
            "system_prompt": with_note(self.system_prompt),
            "extensions": [{"path": relative, "file": file} for relative, file in self.extensions],
            "skills": list(self.skills),
            "tools": list(self.tools),
            "vended_tools": list(VENDED_TOOLS),
            "tool_descriptions": dict(self.tool_descriptions),
            "context": dict(self.context),
            "tool_execution": dict(self.tool_execution),
            "roles": [{**role, "system_prompt": with_note(role["system_prompt"])} for role in self.roles],
            "model": dict(self.model_config),
            "script_file": self.script_file,
            "max_turns": self.max_turns,
            "retry": {
                "max_attempts": self.max_model_attempts,
                "initial_delay_s": RETRY_INITIAL_DELAY_S,
                "max_delay_s": RETRY_MAX_DELAY_S,
            },
            "trace_file": str(trace_dir / TRACE_FILE),
            "result_file": str(trace_dir / RESULT_FILE),
            "child_pgids_file": str(trace_dir / CHILD_PGIDS_FILE),
            "messages_file": str(trace_dir / MESSAGES_FILE),
            "messages_dir": str(trace_dir / MESSAGES_DIR),
            "entry_label": ENTRY_LABEL,
        }
