"""The Pi adapter: the only code in HIVE that knows Pi's CLI, file layout and event format.

A Pi candidate is a directory of Pi-native files (see VALVES.md). Each task runs as one
`pi --mode json -p` process. A candidate may also declare a team (`team.toml` plus
`agents/<role>.md`, validated, shaped and compiled in team.py; tasks/pi-team-topologies.md):
main's argv then gains its team tools and `-e` HIVE's runtime, and its environment the
compiled plan (HIVE_TEAM, HIVE_TEAM_DEPTH, HIVE_TEAM_DEADLINE_MS); a candidate without a team
runs exactly as before. Behaviour below was checked against Pi 0.75.3's installed
source (dist/config.js, dist/cli/args.js, dist/main.js, dist/core/resource-loader.js,
dist/core/sdk.js, dist/core/skills.js, dist/modes/print-mode.js, pi-agent-core agent-loop.js):

- `--system-prompt` / `--append-system-prompt` read the value as a file when it is an
  existing path, else use it as literal text. Without them Pi discovers SYSTEM.md and
  APPEND_SYSTEM.md in `<cwd>/.pi/` and the user's global agent dir; an empty value stops
  that discovery and still gives the stock preamble, so we always pass one.
- `--no-extensions` / `--no-skills` drop discovered resources but keep explicit `-e` / `--skill`.
- `--prompt-template` / `--skill` load explicit files even under `--no-prompt-templates` /
  `--no-skills` (resource-loader.js reload). A single-file skill is named by its frontmatter
  `name`, else by its parent directory (skills.js loadSkillFromFile): "skills" for every file
  in skills/, so validation requires the name. A template is named by its file stem and runs
  only when the prompt, after `input` handlers, starts with `/<name>` (agent-session.js prompt).
- `-e <dir>` loads a package: its package.json `pi` manifest if any, else whatever sits in its
  `extensions/`, `skills/`, `prompts/` and `themes/` directories, else its index.ts / index.js
  (package-manager.js collectPackageResources, loader.js). Pi names the package by the
  directory in its diagnostics (checked with the real binary). Validation allows only the
  index form, so nothing in a package loads unvalidated.
- The flags don't stop Pi reading settings.json (retry, compaction, shell, thinking budgets)
  and models.json (base URLs, costs) from its agent dir. Pi takes that dir from
  $PI_CODING_AGENT_DIR (config.js getAgentDir), so every run gets a fresh one: a link to the
  user's fd/rg binaries, a settings.json (a locked block plus the candidate's allowlisted keys,
  pi_settings), and then either (offline, no endpoint) a link to the user's credentials and no
  models.json, or (a model gateway endpoint) no credentials and a models.json that sends all
  traffic to the gateway (gateway_models_json).
- Pi also reads `<cwd>/.pi/settings.json` over the agent dir's (settings-manager.js
  FileSettingsStorage), and no flag turns that off. A task workdir carrying one would replace
  the experiment's settings, so the run refuses to start (see PiAgent.run).
- Child agents (P6): a `pi` process started without `--session-dir` writes its session into
  $PI_CODING_AGENT_SESSION_DIR (main.js; checked with the real binary), which each run points
  at `<trace dir>/children`. An in-process child session (createAgentSession) writes into
  `<agent dir>/sessions/` (session-manager.js getDefaultSessionDir), which is copied into the
  trace before the agent dir is removed. The model check reads every one of these sessions.
- models.json can override a built-in provider without redefining its models
  (core/model-registry.js): `{"providers": {"<provider>": {"baseUrl": ..., "apiKey": ...}}}`
  passes ProviderConfigSchema and validateConfig ("override-only" needs just a baseUrl), and
  loadBuiltInModels swaps the baseUrl into every built-in model of that provider, keeping
  their ids, api type (openai-responses for openai) and prices. The apiKey is used only when
  auth storage has no key for the provider (getApiKeyAndHeaders), and auth storage reads
  auth.json, then the provider's environment variable (auth-storage.js getApiKey,
  pi-ai env-api-keys.js). So a gateway run links no auth.json and strips credential
  variables from Pi's environment; the apiKey value is resolved as "!command", then as an
  environment variable name, then as a literal (resolve-config-value.js), so a token
  starting with "!" is refused.
- Agent attribution: the gateway models.json also sets `"headers": {"x-hive-agent":
  "HIVE_AGENT"}`. Header values resolve the same way, per request and uncached
  (model-registry.js getApiKeyAndHeaders, resolveHeadersOrThrow), so each Pi process sends
  its own $HIVE_AGENT and the gateway records it on every call (checked with the real binary
  on the host and in the container). The run's own Pi is always "main" (trial_environment,
  CONTAINER_ENV); a process without the variable would send the literal name.
- Reasoning effort: for a reasoning model, pi-ai's openai-responses provider always sends
  `reasoning.effort`: the `--thinking` level, after the session clamps it to the levels the
  model supports (pi-ai models.js clampThinkingLevel), or at "off" the model's off mapping
  ("none" by default). gpt-5-nano maps off to null, i.e. unsupported, so "off" clamps to
  "minimal"; checked with the real binary through the gateway. So Pi can never send "no
  effort" to a reasoning model: a gateway run needs `[model] thinking` set to a level the
  model supports, or the gateway refuses every call (P3) and the trial is model_mismatch.
  The adapter passes the experiment's level unchanged and leaves that verdict to the gateway.
- `--tools` is an allowlist over built-in and extension tools alike.
- A positional argument starting with "-" or "@" is parsed as a flag or a file reference,
  and piped stdin is read into the prompt. So such instructions go on stdin, and stdin is
  otherwise closed (an inherited open stdin would make Pi wait forever).
- With stdin not a TTY, Pi takes over stdout before printing anything, so `--version`
  arrives on stderr.
- JSON mode exits 0 on provider errors, so the exit code is not a verdict (P8). What is:
  a normal run always ends its stream with `agent_end`, after the last assistant message.
  A run killed by a signal, or one whose stream stops early, crashed. A run also ends
  normally when every tool result of the last batch says `terminate: true` (pi-agent-core
  agent-loop.js): its last message then stops on "toolUse", the flag rides on each
  `tool_execution_end` event's `result`, and `agent_end` follows (checked with the real
  binary). The answer is then the tool results' text.
- Every assistant message carries a `provider` and `model`, filled in from the model Pi was
  configured with, never from the provider's response (pi-ai openai-responses.js). Extensions
  can call setModel / setThinkingLevel, and Pi's model resolver fuzzy-matches ids without a
  warning, so the adapter checks those fields, and the session files' model and thinking
  entries, against the experiment's ModelSpec (P3). A rewrite of the request payload itself
  (`before_provider_request`) would not show in those fields; the model gateway sees the
  payload and refuses another model, effort or sampling parameter on every real run, so the
  hook is allowed. Calls to setModel, setThinkingLevel and (un)registerProvider are rejected
  statically, best effort: registerProvider can route a run past the gateway altogether.
- Usage comes from each assistant message's `usage`. Compaction's summary call is the
  exception: it emits no message and Pi keeps no usage for it, only a `compaction` entry in
  the session file, so the adapter adds an upper-bound estimate per entry (compaction_usage).
  These figures, and the cost Pi prices from its built-in model table, are what an offline
  run reports. They are not authoritative: on a gateway run the gateway's ledger is the
  authority for usage and cost (P12), and the controller replaces the adapter's numbers
  with it. The adapter still reports them, as a cross-check.
- Extensions (see extension_spec() and EXTENSIONS_API.md). Pi loads every `-e` file, and if
  any failed it prints `Error: Failed to load extension "<path>": ...` per failure and exits
  1 before the session header (main.js reportDiagnostics; core/extensions/loader.js). So
  once the header or `agent_start` is on stdout, every `-e` file loaded: that is the
  positive half of the load report, which Pi has nowhere else. An extension handler that
  throws mid-run prints `Extension error (<path>): ...` (print-mode.js) and the run goes on.
  Extension code that throws outside a handler crashes Node with a stack trace naming the
  file. A tool's execute() that throws, and a `tool_call` handler that throws, become error
  tool results the model sees, with nothing on stderr (runner.js emitToolCall has no catch).
- Bash tool commands run detached, in their own session. Pi kills them on SIGTERM, not on
  SIGKILL, so a timeout sends SIGTERM first. A command that daemonizes, or a process an
  extension starts, can outlive even that, so every run carries a trial marker and what it
  left behind is killed afterwards (hive.agents.process.TrialProcesses).

In a container (`[execution] backend = "docker"`, hive/sandbox). `build(..., sandbox=backend)`
checks the pinned image (hive.sandbox.images.PI_IMAGE: present, built from the repo's current
docker/pi/ inputs) and runs the same `pi --version` check inside it, so `[agent] pi_version`
pins the image exactly as it pins the host binary. `run(..., sandbox=trial)` then runs the same
argv in the image's `pi`, with these differences from the host path, each forced by the
container:

- mounts, each at its host path: the workdir and trace dir (read-write), the per-run agent
  dir (read-write: Pi writes lock files and in-process child sessions there) and the
  candidate root (read-only), plus, for a team candidate, HIVE's team runtime (read-only, one
  file; team.py). Nothing else of the host is visible;
- the agent dir links nothing: the user's fd/rg binaries are host binaries, and the image has
  its own on PATH. A gateway run's models.json is written as on the host, with the endpoint
  the controller gave (the egress relay, same per-trial token);
- the environment is built from nothing (LANG and the two Pi dirs; the backend adds HOME on
  the container's tmpfs and the proxy variables), not the controller's minus credentials;
- Pi's stdout and stderr go to files outside every mount, then into the trace as on the host;
- a timeout stops the container itself (TERM, then KILL), which ends every process it holds,
  so no trial marker is needed. A process killed by a signal reports exit code 128+N there,
  not -N, and is then classified by the missing `agent_end` like any other crash.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from hive.agents.pi.surface import PI_SURFACE, SETTINGS_FILE_KEYS
from hive.agents.pi.team import (
    AGENTS_DIR,
    ENTRY_AGENT,
    ROLE_NAME,
    TEAM_DEADLINE_RESERVE_S,
    TEAM_FILE,
    TEAM_RUNTIME,
    TEAM_TOOLS,
    Team,
    TeamPlan,
    compile_team,
    read_team,
    team_environment,
)
from hive.agents.pi.vendor_reference import REFERENCE_DIR
from hive.agents.process import TRIAL_MARKER_ENV, TrialProcesses, new_trial_marker
from hive.agents.references import missing_reference_problems
from hive.candidate import MANIFEST, Candidate, content_files
from hive.contracts import (
    AGENT_LABEL_HEADER,
    EXTENSIONS_DIR,
    AgentResult,
    ExtensionLoad,
    ExtensionSpec,
    LifecyclePoint,
    LoadReport,
    ModelEndpoint,
    ModelSpec,
    Task,
    TeamAgent,
    TeamRecord,
    Usage,
)
from hive.extensions import HIVE_EXTENSION_PREFIX, load_problem
from hive.sandbox.docker import ContainerRun, DockerBackend, DockerTrial, Mount
from hive.sandbox.images import PI_IMAGE, ImageSpec

THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh")
# Used when the experiment's ModelSpec leaves `thinking` unset.
DEFAULT_THINKING = "low"
DEFAULT_TOOLS = ("read", "bash", "edit", "write")
VALVE_NAMES = ("tools",)

SYSTEM_PROMPT_FILE = "SYSTEM.md"
APPEND_SYSTEM_PROMPT_FILE = "APPEND_SYSTEM.md"
SETTINGS_FILE = "settings.json"
SKILLS_DIR = "skills"
SKILL_FILE = "SKILL.md"
PROMPTS_DIR = "prompts"
MARKDOWN_SUFFIX = ".md"
EXTENSION_SUFFIXES = (".ts", ".js")
# Every file a package can import as code, all read by the static checks.
MODULE_SUFFIXES = (".ts", ".js", ".mts", ".cts", ".mjs", ".cjs", ".tsx", ".jsx")
# The files that make extensions/<name>/ one package, in the order Pi tries them (loader.js).
PACKAGE_ENTRIES = ("index.ts", "index.js")
PACKAGE_MANIFEST = "package.json"
# Directories Pi collects from a package's root besides, or instead of, its index file
# (package-manager.js RESOURCE_TYPES); they would load files validation never saw.
PACKAGE_RESOURCE_DIRS = ("extensions", "skills", "prompts", "themes")
# agents/ and team.toml are the candidate's team (team.py); without them the candidate is one agent.
DIRECTORIES = (EXTENSIONS_DIR, SKILLS_DIR, PROMPTS_DIR, AGENTS_DIR)
ALLOWED_TOP_LEVEL = {
    MANIFEST, "README.md", SYSTEM_PROMPT_FILE, APPEND_SYSTEM_PROMPT_FILE, SETTINGS_FILE, TEAM_FILE, *DIRECTORIES,
}  # fmt: skip
# Directories whose paths a prompt may name; a named path must ship (hive.agents.references).
REFERENCED_DIRECTORIES = (EXTENSIONS_DIR, SKILLS_DIR, AGENTS_DIR)
# A template runs as `/<name> args`: no whitespace, and no ':' (skills run as `/skill:<name>`).
PROMPT_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")

DEFAULT_SETTINGS: Mapping[str, Any] = {"pi_bin": "pi", "pi_version": None, "timeout_s": 600, "offline": True}

# Isolation from resources Pi would discover in the user's global config and the project.
ISOLATION_FLAGS = ("--no-extensions", "--no-skills", "--no-prompt-templates", "--no-context-files")

ENV_AGENT_DIR = "PI_CODING_AGENT_DIR"
ENV_SESSION_DIR = "PI_CODING_AGENT_SESSION_DIR"
# Pi's project settings, read from the working directory over the agent dir's.
PROJECT_SETTINGS = Path(".pi") / SETTINGS_FILE
# In the trace dir: the run's own session, and every child agent's (see module doc).
SESSION_TRACE_DIR = "session"
CHILDREN_TRACE_DIR = "children"
AGENT_DIR_SESSIONS = "sessions"
# What HIVE's team runtime (team/hive-team.ts) leaves in the trace of a team run: one record log
# per process in team/, and each helper's session, event stream and stderr in children/<id>/.
TEAM_TRACE_DIR = "team"
TEAM_LOG_FILE = re.compile(r"^log-(.+)\.jsonl$")
CHILD_STDERR_FILE = "stderr.txt"
TEAM_SUMMARY_FILE = "team_summary.json"
MISSING_SUFFIX = ".MISSING"
# A helper's label: "<role>-<n>" (the runtime's slot index). Records naming anything else are not
# trusted: the trace is writable by the agent, and an id becomes a file name here.
HELPER_ID = re.compile(r"^([a-z][a-z0-9_]{0,31})-([0-9]{1,6})$")
# The load-report name of HIVE's team runtime (hive.extensions.HIVE_EXTENSION_PREFIX).
TEAM_RUNTIME_EXTENSION = f"{HIVE_EXTENSION_PREFIX}team"
TOKEN_CLASSES = ("coordination", "work", "answer")
TOKEN_CLASS_BASIS = (
    "estimate from the agents' own sessions: each assistant turn's tokens (input, output, cache read and "
    "write) as coordination (every tool call is a team tool), work (any other tool call) or answer (no tool call)"
)
AGENT_DIR_SESSIONS_COPY = "agent-dir-sessions"
# Linked, never copied, from the user's real agent dir: credentials are secrets, and bin/
# holds the fd/rg binaries Pi's grep/find tools need when it can't download them offline.
LINKED_AGENT_ENTRIES = ("auth.json", "bin")
# A gateway run links no credentials: the per-trial token in models.json is Pi's only key.
GATEWAY_LINKED_AGENT_ENTRIES = ("bin",)
# A container links nothing: the links would name host paths, and the image has fd and rg.
CONTAINER_LINKED_AGENT_ENTRIES: tuple[str, ...] = ()
# Which agent of a trial a Pi process is. models.json names this variable as the value of
# AGENT_LABEL_HEADER, and Pi 0.75.3 resolves a header value as process.env[value] || value
# (resolve-config-value.js) on every request, so each process labels its own gateway calls.
# The run's own Pi is always "main"; a team's helpers get their own labels.
ENV_AGENT_LABEL = "HIVE_AGENT"
MAIN_AGENT_LABEL = "main"
# Pi's whole environment in a container (the backend adds HOME and the proxy variables).
CONTAINER_ENV = {"LANG": "C.UTF-8", ENV_AGENT_LABEL: MAIN_AGENT_LABEL}
MODELS_FILE = "models.json"
# Environment variables a gateway run never passes to Pi: every provider key pi-ai reads
# (env-api-keys.js: OPENAI_API_KEY, ANTHROPIC_OAUTH_TOKEN, HF_TOKEN, AWS_BEARER_TOKEN_BEDROCK,
# ...), and any other secret-looking variable, since candidate code runs in that process.
CREDENTIAL_ENV_NAME = re.compile(r"API_KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|^AWS_", re.IGNORECASE)
# Compaction's summary call (Pi 0.75.3: compaction.js caps the history summary at 0.8 of
# compaction.reserveTokens and a split turn's prefix summary at 0.5; settings-manager.js
# defaults reserveTokens to 16384). Pi records no usage for the call, so these caps are what
# the adapter charges for its output: an upper bound, so the budget errs high (P12).
COMPACTION_RESERVE_TOKENS = 16384
COMPACTION_SUMMARY_SHARE = 0.8
COMPACTION_TURN_PREFIX_SHARE = 0.5
COMPACTION_SUMMARY_MAX_OUTPUT_TOKENS = int(COMPACTION_SUMMARY_SHARE * COMPACTION_RESERVE_TOKENS)
COMPACTION_TURN_PREFIX_MAX_OUTPUT_TOKENS = int(COMPACTION_TURN_PREFIX_SHARE * COMPACTION_RESERVE_TOKENS)
# compaction.js joins a split turn's two summaries with this heading.
SPLIT_TURN_SUMMARY_MARKER = "**Turn Context (split turn):**"

# Pi's own extension diagnostics on stderr (see module doc).
LOAD_ERROR_LINE = re.compile(r'Failed to load extension "([^"]+)": ?(.*)$')
DIAGNOSTIC_START = re.compile(r"^(?:Error|Warning): ")
RUNTIME_ERROR_PREFIX = "Extension error ("
RUNTIME_ERROR_LINE = re.compile(r"^Extension error \((.+?)\): ?(.*)$")
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
QUOTA_PATTERN = re.compile(r"\b429\b|rate[ _-]?limit|too many requests|quota|billing", re.IGNORECASE)
COMPLETED_STOP_REASONS = ("stop", "length")
TOOL_USE_STOP_REASON = "toolUse"

VERSION_CHECK_TIMEOUT_S = 30
# How long Pi gets after SIGTERM to kill its detached bash commands before the SIGKILL.
TERM_GRACE_S = 5.0
# After killing the process group, how long to wait for the pipes to drain.
KILL_DRAIN_TIMEOUT_S = 10
STDERR_TAIL_CHARS = 2000

VALVES_DOC = Path(__file__).with_name("VALVES.md")
EXTENSIONS_API_DOC = Path(__file__).with_name("EXTENSIONS_API.md")


class PiVersionMismatch(RuntimeError):
    """The installed Pi is not the version the experiment pinned (P13)."""


@dataclass(frozen=True)
class ExtensionUnit:
    """One extension as Pi loads it: a file, or a package directory, plus every module in it."""

    path: Path  # absolute, as passed with -e
    sources: tuple[Path, ...]  # every .ts / .js file it is made of, for the static checks


@dataclass(frozen=True)
class PiLayout:
    """The Pi-native files of a candidate, as absolute paths, plus anything that doesn't fit."""

    system_prompt: Path | None
    append_system_prompt: Path | None
    extensions: tuple[ExtensionUnit, ...]
    skills: tuple[Path, ...]  # skill directories and single-file skills, as passed with --skill
    prompts: tuple[Path, ...]
    settings: Mapping[str, Any]  # the candidate's settings.json; {} when absent or invalid
    problems: tuple[str, ...]
    team: Team | None = None  # team.toml with its roles; None for a single-agent candidate
    roles: tuple[Path, ...] = ()  # the agents/<role>.md prompt files


def read_layout(root: Path) -> PiLayout:
    """Classify every content file. Uses the candidate's own file list, so hashed == checked."""
    problems: list[str] = []
    single_extensions: list[Path] = []
    packages: dict[str, list[PurePosixPath]] = {}  # name -> files, relative to the package
    skill_files: dict[str, set[str]] = {}
    file_skills: list[Path] = []
    prompts: list[Path] = []
    role_files: list[PurePosixPath] = []

    for relative in content_files(root):
        parts = PurePosixPath(relative.as_posix()).parts
        top = parts[0]
        if top not in ALLOWED_TOP_LEVEL:
            problems.append(f"unknown top-level entry '{top}' (allowed: {', '.join(sorted(ALLOWED_TOP_LEVEL))})")
        elif top in DIRECTORIES and len(parts) == 1:
            problems.append(f"'{top}' must be a directory")
        elif top not in DIRECTORIES and len(parts) > 1:
            problems.append(f"'{top}' must be a file, not a directory")
        elif top == EXTENSIONS_DIR:
            if len(parts) > 2:
                packages.setdefault(parts[1], []).append(PurePosixPath(*parts[2:]))
            elif relative.suffix not in EXTENSION_SUFFIXES:
                problems.append(f"'{relative.as_posix()}': extensions must end in .ts or .js")
            else:
                single_extensions.append(root / relative)
        elif top == SKILLS_DIR:
            if len(parts) > 2:
                skill_files.setdefault(parts[1], set()).add("/".join(parts[2:]))
            elif relative.suffix == MARKDOWN_SUFFIX:
                file_skills.append(root / relative)
            else:
                problems.append(
                    f"'{relative.as_posix()}': skills/ may only contain skill directories and single-file "
                    "skills (<name>.md)"
                )
        elif top == PROMPTS_DIR:
            if len(parts) > 2 or relative.suffix != MARKDOWN_SUFFIX:
                problems.append(f"'{relative.as_posix()}': prompt templates must be .md files directly in prompts/")
            else:
                prompts.append(root / relative)
        elif top == AGENTS_DIR:
            role_files.append(PurePosixPath(relative.as_posix()))

    team, team_problems = read_team(root, role_files)
    problems.extend(team_problems)

    extensions = [ExtensionUnit(path, (path,)) for path in single_extensions]
    for name in sorted(packages):
        package_dir = root / EXTENSIONS_DIR / name
        package_issues = package_problems(f"{EXTENSIONS_DIR}/{name}", packages[name])
        problems.extend(package_issues)
        if not package_issues:
            sources = sorted(package_dir / file for file in packages[name] if file.suffix in MODULE_SUFFIXES)
            extensions.append(ExtensionUnit(package_dir, tuple(sources)))

    # Empty skill directories hold no content files, so look for them directly.
    skills_root = root / SKILLS_DIR
    if skills_root.is_dir():
        for entry in skills_root.iterdir():
            if entry.is_dir() and not entry.name.startswith(".") and entry.name not in skill_files:
                skill_files[entry.name] = set()

    skills: list[Path] = []
    for name in sorted(skill_files):
        if SKILL_FILE not in skill_files[name]:
            problems.append(f"'skills/{name}' has no {SKILL_FILE}")
        else:
            skills.append(skills_root / name)
    skills = sorted([*skills, *file_skills], key=lambda path: path.name)
    skill_names: dict[str, str] = {}  # the name Pi will use -> the skill that claimed it first
    for skill in skills:
        problems.extend(skill_problems(skill, skill_names))

    for prompt in sorted(prompts):
        problems.extend(prompt_problems(prompt))

    settings, settings_issues = read_candidate_settings(root / SETTINGS_FILE)
    problems.extend(settings_issues)

    system_prompt = root / SYSTEM_PROMPT_FILE
    append_prompt = root / APPEND_SYSTEM_PROMPT_FILE
    if system_prompt.is_file() and not system_prompt.read_text(encoding="utf-8", errors="replace").strip():
        problems.append(f"{SYSTEM_PROMPT_FILE} is empty; delete it to use Pi's stock system prompt")

    return PiLayout(
        system_prompt=system_prompt if system_prompt.is_file() else None,
        append_system_prompt=append_prompt if append_prompt.is_file() else None,
        extensions=tuple(sorted(extensions, key=lambda unit: unit.path)),
        skills=tuple(skills),
        prompts=tuple(sorted(prompts)),
        settings=settings,
        problems=tuple(problems),
        team=team,
        roles=tuple(sorted(root / file for file in role_files)) if team is not None else (),
    )


def package_problems(where: str, files: Sequence[PurePosixPath]) -> list[str]:
    """Why Pi would not load the package at `where` as exactly its index file plus helpers."""
    problems = []
    entries = [entry for entry in PACKAGE_ENTRIES if PurePosixPath(entry) in files]
    if not entries:
        problems.append(
            f"'{where}' is an extension package without index.ts or index.js; Pi loads a package from its index file"
        )
    elif len(entries) > 1:
        problems.append(f"'{where}' has both index.ts and index.js; Pi loads only index.ts, so delete index.js")
    for file in files:
        if file.name == PACKAGE_MANIFEST:
            problems.append(
                f"'{where}/{file}': no package.json in an extension package: Pi would follow its \"pi\" manifest "
                "instead of index.ts, and its dependencies can't be installed"
            )
    for directory in sorted({file.parts[0] for file in files if len(file.parts) > 1} & set(PACKAGE_RESOURCE_DIRS)):
        problems.append(
            f"'{where}/{directory}/': Pi loads a package's {directory}/ directory on its own, unvalidated (an "
            "extensions/ directory even replaces index.ts); rename it"
        )
    return problems


def skill_problems(skill: Path, names_seen: dict[str, str]) -> list[str]:
    """Pi silently drops a skill with no frontmatter description, or whose name is taken
    (core/skills.js), and print mode never reports it. Catch both before paying for a run.
    `skill` is a skill directory (its SKILL.md) or a single-file skill."""
    is_file = skill.suffix == MARKDOWN_SUFFIX and skill.is_file()
    where = f"skills/{skill.name}"
    skill_md = skill if is_file else skill / SKILL_FILE
    shown = where if is_file else f"{where}/{SKILL_FILE}"
    frontmatter = parse_frontmatter(skill_md.read_text(encoding="utf-8", errors="replace"))
    problems = []
    if not frontmatter.get("description", "").strip():
        problems.append(f"'{shown}' has no 'description' in its frontmatter; Pi skips a skill without one")
    name = frontmatter.get("name", "").strip()
    if is_file and not name:
        problems.append(
            f"'{where}' has no 'name' in its frontmatter; Pi names a single-file skill after its directory, "
            f"so every unnamed one would be called '{SKILLS_DIR}'"
        )
        return problems
    name = name or skill.name
    if name in names_seen:
        problems.append(f"'{where}': skill name '{name}' is already used by '{names_seen[name]}'; Pi loads only the first")
    else:
        names_seen[name] = where
    return problems


def prompt_problems(prompt: Path) -> list[str]:
    where = f"{PROMPTS_DIR}/{prompt.name}"
    if not PROMPT_NAME.match(prompt.stem):
        return [
            f"'{where}': a template runs as /{prompt.stem}, so its name may hold only letters, digits, '.', '_' "
            "and '-' (and must not start with '.' or '-')"
        ]
    if not frontmatter_body(prompt.read_text(encoding="utf-8", errors="replace")).strip():
        return [f"'{where}' is empty; a template expands to its text"]
    return []


# --- settings.json ---------------------------------------------------------------------------
#
# A candidate's settings.json uses Pi's own key names (P4) and may set only SETTINGS_FILE_KEYS.
# Every other key is classified in surface.PI_SURFACE, and a rejection quotes its reason.


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _int_between(low: int, high: int) -> Callable[[Any], bool]:
    return lambda value: isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _one_of(*choices: str) -> Callable[[Any], bool]:
    return lambda value: isinstance(value, str) and value in choices


SHELL_COMMAND_PREFIX_MAX_CHARS = 4096
# What each settable key accepts: (described for the overseer, check). Same keys as
# SETTINGS_FILE_KEYS (tests/test_pi_adapter.py checks it).
SETTING_RULES: Mapping[str, tuple[str, Callable[[Any], bool]]] = {
    "compaction.enabled": ("true or false", _is_bool),
    "compaction.reserveTokens": ("an integer from 1024 to 200000", _int_between(1024, 200_000)),
    "compaction.keepRecentTokens": ("an integer from 1000 to 1000000", _int_between(1000, 1_000_000)),
    "steeringMode": ('"all" or "one-at-a-time"', _one_of("all", "one-at-a-time")),
    "followUpMode": ('"all" or "one-at-a-time"', _one_of("all", "one-at-a-time")),
    "shellCommandPrefix": (
        f"a string of at most {SHELL_COMMAND_PREFIX_MAX_CHARS} characters with no NUL",
        lambda value: isinstance(value, str) and "\x00" not in value and len(value) <= SHELL_COMMAND_PREFIX_MAX_CHARS,
    ),
    "shellPath": ('"/bin/bash" or "/bin/sh"', _one_of("/bin/bash", "/bin/sh")),
    "images.autoResize": ("true or false", _is_bool),
    "images.blockImages": ("true or false", _is_bool),
}
# Objects that hold settable keys ("compaction", "images").
SETTING_PARENTS = frozenset(key.rsplit(".", 1)[0] for key in SETTINGS_FILE_KEYS if "." in key)


def read_candidate_settings(path: Path) -> tuple[dict[str, Any], list[str]]:
    """(the settings, what is wrong with them). The settings are {} unless the file is valid."""
    if not path.is_file():
        return {}, []
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        return {}, [f"{SETTINGS_FILE} must be a JSON object; it is not valid JSON: {error}"]
    if not isinstance(settings, dict):
        return {}, [f"{SETTINGS_FILE} must be a JSON object of Pi settings; got {type(settings).__name__}"]
    problems = list(setting_problems(settings, ""))
    return (settings if not problems else {}), problems


def setting_problems(settings: Mapping[str, Any], prefix: str) -> Iterator[str]:
    for key, value in settings.items():
        dotted = f"{prefix}{key}"
        if dotted in SETTING_RULES:
            accepted, check = SETTING_RULES[dotted]
            if not check(value):
                yield f"{SETTINGS_FILE}: '{dotted}' must be {accepted}; got {value!r}"
        elif dotted in SETTING_PARENTS:
            if isinstance(value, dict):
                yield from setting_problems(value, f"{dotted}.")
            else:
                yield f"{SETTINGS_FILE}: '{dotted}' must be an object; got {value!r}"
        else:
            yield f"{SETTINGS_FILE}: '{dotted}' can't be set: {why_not_settable(dotted)}"


def why_not_settable(dotted: str) -> str:
    """The classification of a key outside the allowlist, from PI_SURFACE: its lock, or why it
    has no effect, or that Pi has no such setting."""
    entries = [entry for entry in PI_SURFACE.entries if entry.name == dotted or entry.name.startswith(f"{dotted}.")]
    lock = next((entry for entry in entries if entry.status == "lock"), None)
    if lock is not None:
        return f"locked ({lock.reason})"
    if entries:
        return f"it has no effect in a HIVE run ({entries[0].reason})"
    return f"Pi {PI_VERSION} has no such setting (settable: {', '.join(SETTINGS_FILE_KEYS)})"


def locked_settings(model: ModelSpec, thinking: str) -> dict[str, Any]:
    """The settings.json block no candidate can change, written explicitly so a Pi default can't
    move under the experiment (settings-manager.js getters, Pi 0.75.3). Unset in Pi and here:
    retry.provider.timeoutMs and .maxRetries (the provider SDK's defaults) and sessionDir (HIVE
    passes --session-dir). The default model and level are the experiment's, so a child agent
    that names no model runs on it too. See surface.PI_SURFACE for each key's reason."""
    return {
        "defaultProvider": model.provider,
        "defaultModel": model.id,
        "defaultThinkingLevel": thinking,
        "enabledModels": [],
        "thinkingBudgets": {"minimal": 1024, "low": 2048, "medium": 8192, "high": 16384},  # pi-ai's defaults
        "retry": {"enabled": True, "maxRetries": 3, "baseDelayMs": 2000, "provider": {"maxRetryDelayMs": 60000}},
        # Pi's default is "auto", which only changes anything for providers that speak websockets;
        # the gateway is plain HTTP.
        "transport": "sse",
        "packages": [],
        "extensions": [],
        "skills": [],
        "prompts": [],
        "themes": [],
        "enableInstallTelemetry": False,
    }


def pi_settings(model: ModelSpec, thinking: str, candidate_settings: Mapping[str, Any]) -> dict[str, Any]:
    """What a run's settings.json holds: the candidate's keys over the locked block. The two
    never share a top-level key (tests/test_pi_adapter.py), so a plain merge is exact."""
    return {**locked_settings(model, thinking), **candidate_settings}


def compaction_reserve_tokens(settings: Mapping[str, Any]) -> int:
    compaction = settings.get("compaction")
    reserve = compaction.get("reserveTokens") if isinstance(compaction, Mapping) else None
    return reserve if isinstance(reserve, int) and not isinstance(reserve, bool) else COMPACTION_RESERVE_TOKENS


FRONTMATTER_KEY = re.compile(r"^([^\s#:][^:]*):(?:\s+(.*))?$")
BLOCK_SCALAR = re.compile(r"^[|>][+-]?[0-9]?(\s+#.*)?$")
YAML_NULLS = ("", "~", "null", "Null", "NULL")


def parse_frontmatter(text: str) -> dict[str, str]:
    """Top-level string fields of a `---` YAML frontmatter block, located as Pi locates it
    (utils/frontmatter.js). Stdlib has no YAML parser, so this reads the forms a skill header
    uses: plain, quoted, multi-line plain and `|` / `>` block scalars."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("---"):
        return {}
    end = normalized.find("\n---", 3)
    if end == -1:
        return {}
    lines = normalized[4:end].split("\n")

    fields: dict[str, str] = {}
    index = 0
    while index < len(lines):
        match = FRONTMATTER_KEY.match(lines[index])
        index += 1
        if not match:
            continue
        key, value = match.group(1).strip(), (match.group(2) or "").strip()
        # Indented lines that follow belong to this key (a block scalar or a wrapped plain value).
        continuation = []
        while index < len(lines) and (not lines[index].strip() or lines[index][:1] in (" ", "\t")):
            continuation.append(lines[index].strip())
            index += 1
        if BLOCK_SCALAR.match(value):
            fields[key] = "\n".join(continuation).strip()
        elif value[:1] in ("'", '"'):
            quoted = " ".join([value, *continuation]).strip()
            fields[key] = quoted[1:-1] if len(quoted) >= 2 and quoted[-1] == quoted[0] else quoted[1:]
        else:
            plain = " ".join([re.sub(r"\s+#.*$", "", value), *continuation]).strip()
            fields[key] = "" if plain in YAML_NULLS else plain
    return fields


def frontmatter_body(text: str) -> str:
    """The text after a leading `---` frontmatter block, located as parse_frontmatter does."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("---"):
        return normalized
    end = normalized.find("\n---", 3)
    return normalized if end == -1 else normalized[end + 4 :]


def valve_problems(valves: Mapping[str, Any]) -> list[str]:
    problems = [
        f"unknown valve '{name}' (allowed: {', '.join(VALVE_NAMES)})" for name in valves if name not in VALVE_NAMES
    ]
    tools = valves.get("tools", list(DEFAULT_TOOLS))
    if not isinstance(tools, list):
        problems.append(f"valve 'tools' must be a list of tool names; got {tools!r}")
    else:
        for tool in tools:
            # Tool names travel comma-joined in one --tools argument.
            if not isinstance(tool, str) or not tool.strip() or "," in tool or tool != tool.strip():
                problems.append(f"valve 'tools' has an invalid tool name {tool!r}")
            elif tool in TEAM_TOOLS:
                problems.append(
                    f"valve 'tools' lists '{tool}', a team tool: HIVE adds team tools to main from {TEAM_FILE}'s "
                    "edges, so leave it out"
                )
    return problems


# --- extensions ---------------------------------------------------------------------------
#
# The catalog below maps HIVE's neutral lifecycle points onto Pi 0.75.3's extension API. Every
# entry was checked against the installed dist/core/extensions/{types.d.ts,runner.js,loader.js},
# dist/core/sdk.js and pi-agent-core agent-loop.js, and the failure rows by running Pi offline
# with a fake provider. The caveats carry the semantics that differ from other frameworks,
# because a bare "supported" would mislead the overseer.

PI_VERSION = "0.75.3"

PI_LIFECYCLE = (
    LifecyclePoint(
        id="before_run",
        support="supported",
        native_api='pi.on("session_start"), pi.on("input"), pi.on("before_agent_start")',
        can_modify='input returns {action: "transform", text} to rewrite the task prompt; before_agent_start '
        "returns {message} to add a custom message the model sees; session_start only observes",
        caveats="before_agent_start fires once per prompt, and HIVE sends one prompt per task. "
        'input returning {action: "handled"} skips the model, so the run ends with no answer (agent_error).',
    ),
    LifecyclePoint(
        id="system_prompt",
        support="supported",
        native_api='pi.on("before_agent_start")',
        can_modify="return {systemPrompt} to replace the system prompt; event.systemPrompt is the current one "
        "and event.systemPromptOptions its structured parts",
        caveats="Handlers chain in load order, each seeing the previous result. For fixed text, editing "
        "SYSTEM.md or APPEND_SYSTEM.md is simpler and cheaper to get right.",
    ),
    LifecyclePoint(
        id="before_model_call",
        support="supported",
        native_api='pi.on("context")',
        can_modify="return {messages} to replace the message list sent on this model call",
        caveats="event.messages is a deep copy and the edit applies to this one call only: it is not saved, "
        "so a handler must re-apply it on every call. Handlers chain.",
    ),
    LifecyclePoint(
        id="after_model_call",
        support="partial",
        native_api='pi.on("message_end"), pi.on("after_provider_response")',
        can_modify="message_end returns {message} to replace the finished message (same role only), in place, "
        "before its tool calls run, so it can repair them; after_provider_response observes the HTTP status "
        "and headers",
        caveats="There is no retry hook: an extension cannot have a model call redone. message_end fires for "
        "user, assistant and tool-result messages alike; check event.message.role. The replacement is what Pi "
        "prints and saves, and what HIVE judges the run by, so keep its stopReason, usage, provider and model.",
    ),
    LifecyclePoint(
        id="wrap_model_call",
        support="partial",
        native_api='pi.on("before_provider_request")',
        can_modify="return a replacement for the serialized request payload, e.g. tool_choice, "
        "parallel_tool_calls, truncation, max_output_tokens or prompt-cache keys",
        caveats="Not a wrapper: the handler sees the payload but never the response, and can't redo a call. "
        "The model gateway refuses a payload whose model, reasoning effort or sampling parameters (temperature, "
        "top_p, seed, verbosity, ...) differ from the experiment's, and the trial becomes model_mismatch (P3). "
        "To change the messages a call sends, context (before_model_call) is simpler.",
    ),
    LifecyclePoint(
        id="before_tool_call",
        support="supported",
        native_api='pi.on("tool_call")',
        can_modify="return {block: true, reason} to cancel the call; rewrite its arguments by mutating "
        "event.input in place (Pi does not re-validate them)",
        caveats="Handlers run in load order and stop at the first block; later handlers see earlier "
        "mutations. A throw inside a tool_call handler is not reported as an extension error: Pi turns it "
        "into an error tool result the model sees, and the trial is not marked.",
    ),
    LifecyclePoint(
        id="after_tool_call",
        support="supported",
        native_api='pi.on("tool_result")',
        can_modify="return {content, details, isError} to replace the tool result",
        caveats="Handlers chain in load order, each seeing the previous result.",
    ),
    LifecyclePoint(
        id="register_tool",
        support="supported",
        native_api="pi.registerTool(ToolDefinition)",
        can_modify="add a tool: name, label, description, TypeBox parameters and execute()",
        caveats="The tool is active only if its name is also in [valves].tools; validation rejects a "
        'registerTool({ name: "..." }) string literal missing from it. A tool named like a built-in '
        "replaces the built-in. A throw in execute() becomes an error tool result the model sees. A result "
        "with terminate: true ends the run once every result of its batch says so; HIVE then counts the run "
        "completed with those results' text as the answer. Extensions may not build agents: validation "
        "rejects registering delegate, send_message or read_messages (HIVE's team tools) and any call to "
        "createAgentSession. A team of agents is declared in team.toml and agents/<role>.md instead.",
    ),
    LifecyclePoint(
        id="compaction",
        support="supported",
        native_api='pi.on("session_before_compact"), pi.on("session_compact"), ctx.compact()',
        can_modify="session_before_compact returns {cancel: true}, or {compaction: {summary, firstKeptEntryId, "
        "tokensBefore}} to supply your own summary; session_compact observes the result",
        caveats="Pi checks its threshold (compaction.* in settings.json) only when a run ends, so in a HIVE run "
        "threshold compaction happens after the final answer and helps nothing; compaction.enabled = false "
        "skips it. ctx.compact() aborts the run in progress first. To shrink the context mid-run, use context "
        "(before_model_call). Pi's own summary is a model call with no usage record, so HIVE charges an "
        "upper-bound estimate for it; supplying {compaction} from session_before_compact makes no call and "
        "costs nothing.",
    ),
    LifecyclePoint(
        id="after_run",
        support="partial",
        native_api='pi.on("agent_end"), pi.on("turn_end") with pi.sendUserMessage',
        can_modify='agent_end only observes. To continue the run, call pi.sendUserMessage(text, {deliverAs: '
        '"followUp"}) from turn_end while the run is still going',
        caveats="No hook returns a continue signal. The follow-up route comes from Pi's loop code and is "
        "not verified in print mode; check the trace before relying on it.",
    ),
)

# Methods that change the model, its reasoning effort or its provider (P3). Validation rejects a
# call to any of them, on any object, statically and best effort (forbidden_call_problems).
FORBIDDEN_METHODS = ("setModel", "setThinkingLevel", "registerProvider", "unregisterProvider")
FORBIDDEN_MEMBER_CALL = re.compile(r"\.\s*(" + "|".join(FORBIDDEN_METHODS) + r")\s*\(")

# Markdown: each entry carries its own code spans (hive.extensions renders them as bullets).
PI_FORBIDDEN = (
    "`pi.setModel`",
    "`pi.setThinkingLevel`",
    "`pi.registerProvider`",
    "`pi.unregisterProvider`",
    "Calling any of these four on any object (`ctx.modelRegistry.registerProvider(...)`, a child "
    "session's `setModel(...)`) is rejected by validation. `registerProvider` can route a run past the "
    "model gateway altogether, so it stays forbidden even though the gateway polices every request it sees (P3).",
)

PI_ENTRY_CONVENTION = (
    "default export the factory `(pi: ExtensionAPI) => void | Promise<void>`. Pi calls it once at "
    "startup, before the run, to register handlers and tools. The file is loaded with jiti: TypeScript "
    "is transpiled but never type-checked. It can import Node built-ins, Pi's own packages, `typebox`, "
    "and (relative imports) the other files of its own package."
)

# Pi events -> the neutral points they serve, for the static `registered` list. An event that
# serves two points (before_agent_start) is listed under both.
PI_EVENT_POINTS: Mapping[str, tuple[str, ...]] = {
    "session_start": ("before_run",),
    "input": ("before_run",),
    "before_agent_start": ("before_run", "system_prompt"),
    "context": ("before_model_call",),
    "message_end": ("after_model_call",),
    "after_provider_response": ("after_model_call",),
    "before_provider_request": ("wrap_model_call",),
    "tool_call": ("before_tool_call",),
    "tool_result": ("after_tool_call",),
    "session_before_compact": ("compaction",),
    "session_compact": ("compaction",),
    "agent_end": ("after_run",),
    "turn_end": ("after_run",),
}

# Matched against source whose comments and string contents are blanked (see code_views), so
# text inside a string never counts as a call. An optional type argument may follow `.on`.
ON_CALL = re.compile(r"""\.on\s*(?:<[^<>]*>\s*)?\(\s*(?=["'`])""")
EVENT_NAME = re.compile(r"[A-Za-z_]+")
REGISTER_TOOL_CALL = re.compile(r"\.registerTool\s*\(\s*")
NAME_KEY = re.compile(r"name\s*:\s*")
LITERAL_STRING = re.compile(r"""^(?:"([^"\\\n]*)"|'([^'\\\n]*)'|`([^`\\$]*)`)""")


def pi_extension_spec() -> ExtensionSpec:
    return ExtensionSpec(
        language="typescript",
        suffixes=EXTENSION_SUFFIXES,
        entry_convention=PI_ENTRY_CONVENTION,
        framework_version=PI_VERSION,
        lifecycle=PI_LIFECYCLE,
        forbidden=PI_FORBIDDEN,
        api_reference=EXTENSIONS_API_DOC.read_text(encoding="utf-8"),
        package_entries=PACKAGE_ENTRIES,
        reference_dir=REFERENCE_DIR,
    )


def unit_registered(unit: ExtensionUnit) -> tuple[str, ...]:
    """What an extension hooks: for a package, what any of its modules hooks."""
    registered: set[str] = set()
    for path in unit.sources:
        registered.update(registered_by(path.read_text(encoding="utf-8", errors="replace")))
    return tuple(sorted(registered))


def registered_by(source: str) -> tuple[str, ...]:
    """What an extension's source hooks: neutral point ids, plus "tool:<name>" per literal tool name.

    Static and best effort: Pi records nothing about what an extension registered, and running
    the code to find out would mean running candidate code in the controller. Calls inside
    comments or string literals are ignored; calls built dynamically (a computed event name, a
    tool object passed by variable) are missed, though any registerTool call still counts as
    "register_tool".
    """
    _, skeleton = code_views(source)
    registered = {point for event in hooked_events(source) for point in PI_EVENT_POINTS.get(event, ())}
    if REGISTER_TOOL_CALL.search(skeleton):
        registered.add("register_tool")
    registered.update(f"tool:{name}" for name in literal_tool_names(source))
    return tuple(sorted(registered))


def hooked_events(source: str) -> tuple[str, ...]:
    """Event names passed as a string literal to `.on(...)`, in source order."""
    code, skeleton = code_views(source)
    events: list[str] = []
    for match in ON_CALL.finditer(skeleton):
        name = code[match.end() + 1 : string_end(code, match.end()) - 1]
        if EVENT_NAME.fullmatch(name) and name not in events:
            events.append(name)
    return tuple(events)


def literal_tool_names(source: str) -> tuple[str, ...]:
    """Names in `registerTool({ name: "<literal>", ... })` calls, in source order. A name that is a
    variable, an expression or an interpolated template can't be known statically and is skipped."""
    code, skeleton = code_views(source)
    names: list[str] = []
    for match in REGISTER_TOOL_CALL.finditer(skeleton):
        if code.startswith("{", match.end()):
            name = object_literal_name(code, match.end())
            if name is not None and name not in names:
                names.append(name)
    return tuple(names)


def object_literal_name(code: str, start: int) -> str | None:
    """The string-literal value of the top-level `name` key of the object literal at code[start]."""
    depth = 0
    index = start
    while index < len(code):
        char = code[index]
        if char in "'\"`":
            index = string_end(code, index)
            continue
        if char in "{([":
            depth += 1
        elif char in "})]":
            depth -= 1
            if depth == 0:
                return None
        elif depth == 1 and (index == 0 or not (code[index - 1].isalnum() or code[index - 1] in "_$.")):
            # Only a key of this object: `parameters: Type.Object({ name: ... })` is one level deeper.
            key = NAME_KEY.match(code, index)
            if key is not None:
                value = LITERAL_STRING.match(code[key.end() :])
                if value is None:
                    return None
                return next(group for group in value.groups() if group is not None)
        index += 1
    return None


def string_end(code: str, start: int) -> int:
    """Index just past the string literal opening at code[start] (or the end of the code)."""
    quote = code[start]
    index = start + 1
    while index < len(code):
        if code[index] == "\\":
            index += 2
            continue
        if code[index] == quote:
            return index + 1
        index += 1
    return len(code)


def code_views(source: str) -> tuple[str, str]:
    """Two views of the source, each the same length as it, so an offset in one is the same
    place in the other: `code` has comments blanked, and `skeleton` has string-literal
    contents blanked too (quotes kept). Search the skeleton for calls; read literals from code."""
    code: list[str] = []
    skeleton: list[str] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char in "'\"`":
            end = string_end(source, index)
            literal = source[index:end]
            code.append(literal)
            closed = end - index >= 2 and literal[-1] == char
            inner = literal[1:-1] if closed else literal[1:]
            skeleton.append(char + blank(inner) + (char if closed else ""))
            index = end
            continue
        if source.startswith("//", index):
            newline = source.find("\n", index)
            end = len(source) if newline == -1 else newline
        elif source.startswith("/*", index):
            close = source.find("*/", index + 2)
            end = len(source) if close == -1 else close + 2
        else:
            code.append(char)
            skeleton.append(char)
            index += 1
            continue
        blanked = blank(source[index:end])
        code.append(blanked)
        skeleton.append(blanked)
        index = end
    return "".join(code), "".join(skeleton)


def blank(text: str) -> str:
    """Spaces in place of text, newlines kept."""
    return re.sub(r"[^\n]", " ", text)


def string_literals(source: str) -> Iterator[str]:
    """The contents of every string literal outside comments."""
    code, skeleton = code_views(source)
    index = 0
    while index < len(skeleton):
        if skeleton[index] in "'\"`":
            end = string_end(code, index)
            yield code[index + 1 : end - 1]
            index = end
        else:
            index += 1


def forbidden_call_problems(extensions: Sequence[ExtensionUnit], root: Path) -> list[str]:
    """Extension code that calls a method HIVE forbids (P3), in any module of a package. Static:
    a `.<method>(` call outside comments and strings, or the method name as a whole string
    literal (so `pi["setModel"](...)` is caught too). A name assembled at runtime, or a method
    reached by destructuring, is not caught; the guide forbids it all the same."""
    problems = []
    for path in (source for unit in extensions for source in unit.sources):
        source = path.read_text(encoding="utf-8", errors="replace")
        _, skeleton = code_views(source)
        called = {match.group(1) for match in FORBIDDEN_MEMBER_CALL.finditer(skeleton)}
        called |= set(string_literals(source)) & set(FORBIDDEN_METHODS)
        for method in (method for method in FORBIDDEN_METHODS if method in called):
            problems.append(
                f"'{path.relative_to(root).as_posix()}' calls {method}, which is forbidden: it changes the model, "
                "its reasoning effort or its provider, which the experiment fixes (P3)"
            )
    return problems


# Only HIVE's team runtime builds agents (D12): a team is declared in team.toml so the overseer
# sees it (P11) and every agent's calls are attributed (P12). Spawning `pi` through
# child_process can't be caught statically; the post-run check catches it (unregistered_child).
AGENT_SESSION_FACTORY = "createAgentSession"
AGENT_SESSION_FACTORY_USE = re.compile(rf"(?<![\w$]){AGENT_SESSION_FACTORY}(?![\w$])")


def agent_building_problems(extensions: Sequence[ExtensionUnit], root: Path) -> list[str]:
    """Extension code that registers a team tool or uses createAgentSession, in any module of a
    package. Static: a registerTool name given as a string literal, and the factory named in
    code outside comments and strings (an import, a call, a reference) or as a whole string
    literal (`sdk["createAgentSession"]`). A name assembled at runtime is not caught."""
    problems = []
    for path in (source for unit in extensions for source in unit.sources):
        source = path.read_text(encoding="utf-8", errors="replace")
        shown = path.relative_to(root).as_posix()
        for name in literal_tool_names(source):
            if name in TEAM_TOOLS:
                problems.append(
                    f"'{shown}' registers '{name}', a team tool only HIVE's team runtime may register; declare "
                    f"helper agents in {TEAM_FILE} instead"
                )
        _, skeleton = code_views(source)
        if AGENT_SESSION_FACTORY_USE.search(skeleton) or AGENT_SESSION_FACTORY in set(string_literals(source)):
            problems.append(
                f"'{shown}' uses {AGENT_SESSION_FACTORY}: extensions may not create agents; declare helper agents "
                f"in {TEAM_FILE} instead"
            )
    return problems


def extension_tool_problems(extensions: Sequence[ExtensionUnit], root: Path, valves: Mapping[str, Any]) -> list[str]:
    """Pi silently leaves out an extension tool whose name is not in --tools; catch the cases
    where the name is a string literal, in any module of a package. A name built at runtime
    can't be checked (VALVES.md)."""
    tools = valves.get("tools", list(DEFAULT_TOOLS))
    if not isinstance(tools, list):
        return []  # valve_problems already reports it
    allowed = {tool for tool in tools if isinstance(tool, str)}
    problems = []
    for path in (source for unit in extensions for source in unit.sources):
        for name in literal_tool_names(path.read_text(encoding="utf-8", errors="replace")):
            if name not in allowed and name not in TEAM_TOOLS:  # agent_building_problems reports team tools
                problems.append(
                    f"'{path.relative_to(root).as_posix()}' registers tool '{name}', which is not in "
                    "[valves].tools, so Pi would leave it inactive; add it to tools or remove the registration"
                )
    return problems


def thinking_level(model: ModelSpec) -> str:
    """The reasoning effort is part of the frozen model spec (P3), never a candidate valve."""
    level = DEFAULT_THINKING if model.thinking is None else model.thinking
    if level not in THINKING_LEVELS:
        raise ValueError(f"model thinking level must be one of {', '.join(THINKING_LEVELS)}; got {level!r}")
    return level


def resolve_settings(defaults: Mapping[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    merged = {**DEFAULT_SETTINGS, **defaults, **overrides}
    unknown = sorted(set(merged) - set(DEFAULT_SETTINGS))
    if unknown:
        raise ValueError(f"unknown Pi adapter settings: {', '.join(unknown)} (allowed: {', '.join(DEFAULT_SETTINGS)})")
    if not isinstance(merged["pi_bin"], str) or not merged["pi_bin"]:
        raise ValueError("Pi setting 'pi_bin' must be a non-empty string")
    if merged["pi_version"] is not None and not isinstance(merged["pi_version"], str):
        raise ValueError("Pi setting 'pi_version' must be a string or unset")
    timeout = merged["timeout_s"]
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError(f"Pi setting 'timeout_s' must be a positive number; got {timeout!r}")
    if not isinstance(merged["offline"], bool):
        raise ValueError("Pi setting 'offline' must be true or false")
    return merged


def check_pi_version(pi_bin: str, pinned: str) -> None:
    try:
        completed = subprocess.run(
            [pi_bin, "--version"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=VERSION_CHECK_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PiVersionMismatch(f"could not run '{pi_bin} --version' to check the pinned version {pinned}: {error}")
    installed = reported_version(completed.stdout, completed.stderr)
    if installed != pinned:
        raise PiVersionMismatch(f"Pi version {installed or '(none reported)'} is installed but {pinned} is pinned")


def check_pi_image_version(sandbox: DockerBackend, image: ImageSpec, pinned: str) -> None:
    """The host check, inside the image: `pi --version` must report the pin (P13)."""
    completed = sandbox.image_output(image, [image.executable or "pi", "--version"], VERSION_CHECK_TIMEOUT_S)
    installed = reported_version(completed.stdout, completed.stderr)
    if installed != pinned:
        raise PiVersionMismatch(f"image {image.tag} has Pi {installed or '(none reported)'} but {pinned} is pinned")


def reported_version(stdout: str, stderr: str) -> str:
    # Pi prints the version to stdout on a TTY and to stderr otherwise (see module doc).
    for stream in (stdout, stderr):
        lines = [line.strip() for line in stream.splitlines() if line.strip()]
        if lines:
            return lines[-1]
    return ""


def user_agent_dir() -> Path:
    """The user's real Pi agent dir, resolved the way Pi resolves it (config.js getAgentDir)."""
    configured = os.environ.get(ENV_AGENT_DIR)
    if configured:
        return Path(configured).expanduser().absolute()
    return Path.home() / ".pi" / "agent"


class PiAdapter:
    name = "pi"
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
            problems.extend(extension_tool_problems(layout.extensions, candidate.root, candidate.valves))
            problems.extend(forbidden_call_problems(layout.extensions, candidate.root))
            problems.extend(agent_building_problems(layout.extensions, candidate.root))
            problems.extend(missing_reference_problems(candidate.root, REFERENCED_DIRECTORIES))
            return problems
        except Exception as error:  # validate must never raise; an unreadable candidate is a problem
            return [f"could not inspect candidate at {candidate.root}: {error}"]

    def build(self, candidate: Candidate, model: ModelSpec, settings: Mapping[str, Any],
              sandbox: DockerBackend | None = None) -> PiAgent:  # fmt: skip
        problems = self.validate(candidate)
        if problems:
            raise ValueError(f"candidate {candidate.id} is not a valid Pi candidate: " + "; ".join(problems))
        thinking = thinking_level(model)
        resolved = resolve_settings(self._settings, settings)
        image = None
        if sandbox is None:
            if resolved["pi_version"] is not None:
                check_pi_version(resolved["pi_bin"], resolved["pi_version"])
        else:
            # pi_bin names a host binary; in a container it is the image's own Pi.
            image = PI_IMAGE
            pinned = resolved["pi_version"] or image.framework_version
            if pinned != image.framework_version:
                raise PiVersionMismatch(f"pi_version {pinned} is pinned but the container image {image.tag} "
                                        f"provides {image.framework_version}")  # fmt: skip
            sandbox.check_image(image)
            check_pi_image_version(sandbox, image, pinned)

        layout = read_layout(candidate.root)
        tools = candidate.valves.get("tools", list(DEFAULT_TOOLS))
        # Every Pi of the trial (main and a team's helpers) starts with exactly these flags.
        head = ["--mode", "json", "-p", *ISOLATION_FLAGS, *(["--offline"] if resolved["offline"] else [])]
        team = None
        if layout.team is not None:
            team = compile_team(layout.team, head=head, thinking=thinking, main_tools=tools,
                                trial_timeout_s=float(resolved["timeout_s"]))  # fmt: skip
            tools = list(team.main.tools)
        options = [
            *head,
            "--model", model.qualified,
            "--thinking", thinking,
            *(["--tools", ",".join(tools)] if tools else ["--no-tools"]),
            # An empty value still blocks Pi's SYSTEM.md / APPEND_SYSTEM.md discovery (see module doc).
            "--system-prompt", str(layout.system_prompt or ""),
            "--append-system-prompt", str(layout.append_system_prompt or ""),
        ]  # fmt: skip
        extensions = tuple(
            ExtensionFile(
                relative=unit.path.relative_to(candidate.root).as_posix(),
                path=unit.path,
                registered=unit_registered(unit),
                is_package=unit.path.is_dir(),
            )
            for unit in layout.extensions
        )
        # HIVE's runtime first: Pi loads -e files in order, so it copies its plan and environment
        # before any candidate code runs in the process (a candidate could rewrite process.env).
        if team is not None:
            options += ["-e", str(team.runtime)]
        for extension in extensions:
            options += ["-e", str(extension.path)]
        for skill in layout.skills:
            options += ["--skill", str(skill)]
        for prompt in layout.prompts:
            options += ["--prompt-template", str(prompt)]
        return PiAgent(
            pi_bin=resolved["pi_bin"] if image is None else (image.executable or "pi"),
            options=tuple(options),
            timeout_s=float(resolved["timeout_s"]),
            model=model,
            extensions=extensions,
            # Read now, from the environment HIVE started in, not from whatever a run changes.
            user_agent_dir=user_agent_dir(),
            settings=pi_settings(model, thinking, layout.settings),
            image=image,
            candidate_root=candidate.root.resolve() if image is not None else None,
            team=team,
        )

    def describe_valves(self) -> str:
        return VALVES_DOC.read_text(encoding="utf-8")

    def extension_spec(self) -> ExtensionSpec:
        return pi_extension_spec()

    def describe_topology(self, candidate: Candidate) -> dict[str, Any] | None:
        """The team as data for lineage.json and generation rows; the loop never interprets it (P5).

        A candidate without `team.toml` is `single`. None when the layout or the team has problems.
        """
        layout = read_layout(candidate.root)
        if layout.problems:
            return None
        team = layout.team
        if team is None:
            return {"shape": "single", "roles": [], "edges": [], "limits": None}
        return {
            "shape": team.shape,
            "roles": [{"name": role.name, "description": role.description, "tools": list(role.tools)}
                      for role in team.roles],  # fmt: skip
            "edges": [{"from": edge.source, "to": edge.target, "mode": edge.mode} for edge in team.edges],
            "limits": asdict(team.limits),
        }

    def scope_paths(self) -> dict[str, tuple[str, ...]]:
        """What each scope owns (D15). The topology scope owns `team.toml` and the set of role files:
        adding or removing `agents/<role>.md`. Everything else, and the bodies of existing role
        files, belongs to the other scopes. See `hive.loop.out_of_scope_paths`."""
        return {"topology": (TEAM_FILE, f"{AGENTS_DIR}/")}

    def runtime_files(self) -> tuple[Path, ...]:
        """HIVE-owned code that runs inside a trial and is part of the measuring instrument (P13).
        run_meta.json records each file's sha256."""
        return (TEAM_RUNTIME,)


@dataclass(frozen=True)
class ExtensionFile:
    """One candidate extension (a file or a package) as a run needs it."""

    relative: str  # candidate-relative, as the load report names it: "extensions/guard.ts", "extensions/kit"
    path: Path  # absolute, as passed with -e and as Pi names it on stderr
    registered: tuple[str, ...]  # static, from unit_registered(); read once at build time
    is_package: bool = False  # a directory: a stack trace names one of its modules, not the directory


@dataclass(frozen=True)
class RawRun:
    """What one Pi process left behind, before any interpretation."""

    stdout: str
    stderr: str
    session_entries: tuple[dict[str, Any], ...]  # from the run's own session file(s) in the trace dir
    returncode: int | None  # None when the process never started or was killed on timeout
    timed_out: bool
    wall_clock_s: float
    child_sessions: tuple[tuple[dict[str, Any], ...], ...] = ()  # one per child agent's session file
    child_session_paths: tuple[str, ...] = ()  # each one's path under children/, in the same order
    # A team run's: every record of every team/log-<agent>.jsonl, with "logged_by" (that agent),
    # and the tail of each helper's children/<id>/stderr.txt.
    team_log: tuple[dict[str, Any], ...] = ()
    child_stderr: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ProcessOutcome:
    stdout: bytes
    stderr: bytes
    returncode: int | None
    timed_out: bool
    launch_error: OSError | None


@dataclass(frozen=True)
class PiAgent:
    pi_bin: str
    options: tuple[str, ...]  # everything except the per-run session dir and the instruction
    timeout_s: float
    model: ModelSpec  # what every assistant message must report (P3)
    extensions: tuple[ExtensionFile, ...]  # the candidate's extension files, for the load report
    user_agent_dir: Path  # the user's real Pi agent dir, source of the credential links
    settings: Mapping[str, Any]  # the run's settings.json (pi_settings)
    # Set only when built for containers: the image every run uses, and the candidate to mount.
    image: ImageSpec | None = None
    candidate_root: Path | None = None
    # A team candidate's compiled plan (team.py); None for a single agent, whose run is unchanged.
    team: TeamPlan | None = None

    def run(self, task: Task, workdir: Path, trace_dir: Path, endpoint: ModelEndpoint | None = None,
            sandbox: DockerTrial | None = None) -> AgentResult:  # fmt: skip
        """With `endpoint`, Pi sends every request to the gateway with the per-trial token, and
        sees neither the user's credentials nor provider keys in its environment. With
        `sandbox` (an agent built for containers), Pi runs in the trial's container."""
        trace_dir.mkdir(parents=True, exist_ok=True)
        if (sandbox is None) != (self.image is None):
            # Never fall back to the host silently, and never half-isolate a host build.
            built = "for containers" if self.image is not None else "for the host"
            message = f"this Pi agent was built {built} but run {'without' if sandbox is None else 'with'} a trial sandbox"
            return errored("agent_error", message, Usage(), 0.0, None)
        if sandbox is not None:
            # Mounts appear at their resolved host paths (/var -> /private/var on macOS), so every
            # path Pi is given must be resolved too.
            workdir, trace_dir = workdir.resolve(), trace_dir.resolve()
        if endpoint is not None and endpoint.api_key.startswith("!"):
            # Pi would run it as a shell command (see module doc); a gateway token never is one.
            message = "the model endpoint's token starts with '!', which Pi would run as a command"
            return errored("agent_error", message, Usage(), 0.0, None)
        if (workdir / PROJECT_SETTINGS).exists():
            # Refused, not moved aside: the workspace is the suite's and is graded after the run,
            # so HIVE never edits it, and a file restored late (or never, if HIVE dies mid-run)
            # would change what the grader sees. The class should be workspace_error, which an
            # adapter can't report (AGENT_ERROR_CLASSES); every candidate fails it alike.
            message = (
                f"the task's working directory has {PROJECT_SETTINGS.as_posix()}, which Pi would read over the "
                "experiment's settings (no flag turns it off); the suite's workspace must not ship one"
            )
            return errored("agent_error", message, Usage(), 0.0, None)
        session_dir = trace_dir / SESSION_TRACE_DIR
        children_dir = trace_dir / CHILDREN_TRACE_DIR
        argv = [self.pi_bin, *self.options, "--session-dir", str(session_dir)]
        stdin_text: str | None = None
        if task.instruction.startswith(("-", "@")):
            stdin_text = task.instruction
        else:
            argv.append(task.instruction)

        started = time.monotonic()
        tampered: tuple[str, ...] = ()
        team_env: dict[str, str] = {}
        if self.team is not None:
            # Wall clock, not monotonic: helpers in other processes (and a container) compare it.
            deadline_ms = int((time.time() + self.timeout_s - TEAM_DEADLINE_RESERVE_S) * 1000)
            team_env = team_environment(self.team, deadline_ms)
        try:
            linked = None if sandbox is None else CONTAINER_LINKED_AGENT_ENTRIES
            with isolated_agent_dir(self.user_agent_dir, self.model, endpoint, self.settings, linked) as agent_dir:
                if sandbox is None:
                    env = {
                        **trial_environment(os.environ, endpoint),
                        **team_env,
                        ENV_AGENT_DIR: str(agent_dir),
                        ENV_SESSION_DIR: str(children_dir),
                    }
                    outcome = self._execute(argv, workdir, stdin_text, env)
                else:
                    env = {**CONTAINER_ENV, **team_env, ENV_AGENT_DIR: str(agent_dir.resolve()),
                           ENV_SESSION_DIR: str(children_dir)}  # fmt: skip
                    outcome = self._execute_in_container(sandbox, argv, workdir, trace_dir, agent_dir, stdin_text, env)
                keep_agent_dir_sessions(agent_dir, children_dir)
                if self.team is not None:
                    tampered = locked_settings_changes(agent_dir, workdir, self.settings)
        except OSError as error:  # the temp agent dir could not be made; Pi never ran
            outcome = ProcessOutcome(b"", b"", None, False, error)
        wall_clock_s = time.monotonic() - started

        # message_update lines dropped: each repeats the whole partial message, so they grow quadratically
        # (38 of 39 MB in one trial); final messages are in message_end and in the session file.
        stdout = without_message_updates(outcome.stdout)
        (trace_dir / "events.jsonl").write_bytes(stdout)
        (trace_dir / "stderr.txt").write_bytes(outcome.stderr)

        if outcome.launch_error is not None:
            # Nothing loaded or failed: there is no load report (see load_report_of).
            message = f"could not start Pi ({self.pi_bin}): {outcome.launch_error}"
            return errored("agent_error", message, Usage(), wall_clock_s, None)
        child_paths = session_paths(children_dir)
        raw = RawRun(
            stdout=stdout.decode(errors="replace"),
            stderr=outcome.stderr.decode(errors="replace"),
            session_entries=read_session_entries(session_dir),
            returncode=outcome.returncode,
            timed_out=outcome.timed_out,
            wall_clock_s=wall_clock_s,
            child_sessions=tuple(read_session_file(path) for path in child_paths),
            child_session_paths=tuple(path.relative_to(children_dir).as_posix() for path in child_paths),
            team_log=read_team_log(trace_dir / TEAM_TRACE_DIR) if self.team is not None else (),
            child_stderr=read_child_stderr(children_dir) if self.team is not None else {},
        )
        extensions = self.extensions
        team = None
        if self.team is not None:
            # HIVE's runtime is loaded with -e like a candidate file, so Pi reports it the same way.
            extensions = (*self.extensions, team_runtime_extension(self.team))
            team = replace(analyze_team(raw, self.team), tampered=tampered)
        result = interpret_run(
            raw,
            model=self.model,
            extensions=extensions,
            timeout_s=self.timeout_s,
            compaction_reserve_tokens=compaction_reserve_tokens(self.settings),
            team=team,
        )
        if team is not None:
            write_team_files(trace_dir, team, result)
        elif raw.child_session_paths:
            # No team runtime ran, so every agent session under children/ is a `pi` the run started
            # itself (D12): reported for the controller's check like a team's unregistered child.
            main = TeamAgent(ENTRY_AGENT, ENTRY_AGENT, None, 0, result.status, result.wall_clock_s)
            unregistered = tuple(f"{CHILDREN_TRACE_DIR}/{path}" for path in raw.child_session_paths)
            result = replace(result, team=TeamRecord(shape="single", agents=(main,), max_agents=0,
                                                     unregistered=unregistered))  # fmt: skip
        return result

    def _execute(self, argv: list[str], workdir: Path, stdin_text: str | None, env: Mapping[str, str]) -> ProcessOutcome:
        marker = new_trial_marker()
        env = {**env, TRIAL_MARKER_ENV: marker}
        try:
            # A new session makes Pi the leader of its own process group, so a timeout reaches
            # Pi and its plain children. Bash tool commands run detached in sessions of their
            # own; only Pi's SIGTERM handler reaches them (see stop_process_group).
            process = subprocess.Popen(
                argv,
                cwd=workdir,
                env=dict(env),
                stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
        except OSError as error:
            return ProcessOutcome(b"", b"", None, False, error)
        # What a daemonizing bash command or an extension's own child leaves behind, outside
        # every group Pi or we would signal (see module doc).
        tracked = TrialProcesses(process.pid, marker)
        tracked.start()

        stdin_bytes = stdin_text.encode() if stdin_text is not None else None
        try:
            stdout, stderr = process.communicate(input=stdin_bytes, timeout=self.timeout_s)
            return ProcessOutcome(stdout, stderr, process.returncode, False, None)
        except subprocess.TimeoutExpired as expired:
            stop_process_group(process)
            try:
                stdout, stderr = process.communicate(timeout=KILL_DRAIN_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                # Something outside the group still holds the pipes; keep what we have.
                stdout, stderr = expired.stdout or b"", expired.stderr or b""
            return ProcessOutcome(stdout, stderr, None, True, None)
        finally:
            if process.poll() is None:  # e.g. KeyboardInterrupt mid-run: never leak a Pi process
                stop_process_group(process)
            tracked.kill_all()


    def _execute_in_container(self, sandbox: DockerTrial, argv: list[str], workdir: Path, trace_dir: Path,
                              agent_dir: Path, stdin_text: str | None, env: Mapping[str, str]) -> ProcessOutcome:  # fmt: skip
        assert self.image is not None and self.candidate_root is not None
        mounts = (
            Mount(workdir.resolve(), writable=True),
            Mount(trace_dir.resolve(), writable=True),
            Mount(agent_dir.resolve(), writable=True),
            Mount(self.candidate_root),
            # HIVE's team runtime, read-only and as a single file (D5): every writable mount is
            # the agent's to rewrite, so the code that starts helpers lives in none of them.
            *([Mount(self.team.runtime)] if self.team is not None else []),
        )
        # Pi's streams go outside every mount, so nothing in the container can rewrite them.
        with tempfile.TemporaryDirectory(prefix="hive-pi-streams-") as streams:
            run = ContainerRun(image=self.image, argv=tuple(argv), cwd=workdir.resolve(), mounts=mounts,
                               stdout_path=Path(streams) / "stdout", stderr_path=Path(streams) / "stderr",
                               timeout_s=self.timeout_s, env=env, stdin_text=stdin_text,
                               term_grace_s=TERM_GRACE_S)  # fmt: skip
            outcome = sandbox.run(run)
        return ProcessOutcome(outcome.stdout, outcome.stderr, outcome.returncode, outcome.timed_out,
                              outcome.launch_error)  # fmt: skip


def gateway_models_json(model: ModelSpec, endpoint: ModelEndpoint) -> dict[str, Any]:
    """An override-only models.json entry for the experiment's built-in provider: the same
    models (ids, api type) at the gateway's base URL, with the per-trial token as the key, and
    the agent label header, whose value Pi reads from the env var it names (ENV_AGENT_LABEL)."""
    provider = {"baseUrl": endpoint.base_url, "apiKey": endpoint.api_key,
                "headers": {AGENT_LABEL_HEADER: ENV_AGENT_LABEL}}  # fmt: skip
    return {"providers": {model.provider: provider}}


def trial_environment(environ: Mapping[str, str], endpoint: ModelEndpoint | None) -> dict[str, str]:
    """Pi's environment. Through the gateway, without any credential variable: Pi would
    prefer a provider key there over the token (see module doc). Always labelled as the
    trial's main agent, over any label inherited from the environment."""
    if endpoint is None:
        return {**environ, ENV_AGENT_LABEL: MAIN_AGENT_LABEL}
    kept = {name: value for name, value in environ.items() if not CREDENTIAL_ENV_NAME.search(name)}
    return {**kept, ENV_AGENT_LABEL: MAIN_AGENT_LABEL}


@contextmanager
def isolated_agent_dir(
    real_agent_dir: Path, model: ModelSpec, endpoint: ModelEndpoint | None, settings: Mapping[str, Any],
    linked: Sequence[str] | None = None,
) -> Iterator[Path]:
    """A fresh Pi agent dir outside the repo, removed afterwards. One per run, because Pi
    writes into it (lock files, settings it changes, child sessions) and runs happen
    concurrently. With an endpoint it holds the gateway's models.json and no link to the
    user's credentials. `linked` overrides which entries of the real dir are linked (a
    container links none)."""
    agent_dir = Path(tempfile.mkdtemp(prefix="hive-pi-agent-"))
    try:
        if linked is None:
            linked = LINKED_AGENT_ENTRIES if endpoint is None else GATEWAY_LINKED_AGENT_ENTRIES
        for name in linked:
            source = real_agent_dir / name
            if source.exists():
                (agent_dir / name).symlink_to(source)
        (agent_dir / SETTINGS_FILE).write_text(json.dumps(settings), encoding="utf-8")
        if endpoint is not None:
            models_path = agent_dir / MODELS_FILE
            # Owner-only: it holds the trial's token (mkdtemp already makes the dir 0700).
            fd = os.open(models_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(gateway_models_json(model, endpoint), handle)
        yield agent_dir
    finally:
        # rmtree unlinks the symlinks themselves; it never follows them into the real dir.
        shutil.rmtree(agent_dir, ignore_errors=True)


def stop_process_group(process: subprocess.Popen) -> None:
    """SIGTERM first, so Pi's handler kills its detached bash commands; then SIGKILL whatever
    is left in the group once the grace period is over."""
    signal_group(process, signal.SIGTERM)
    try:
        process.wait(timeout=TERM_GRACE_S)
    except subprocess.TimeoutExpired:
        pass
    signal_group(process, signal.SIGKILL)
    process.wait()


def signal_group(process: subprocess.Popen, signum: signal.Signals) -> None:
    try:
        os.killpg(process.pid, signum)
    except (ProcessLookupError, PermissionError):
        pass


def keep_agent_dir_sessions(agent_dir: Path, children_dir: Path) -> None:
    """Copy the sessions in-process child agents wrote into the agent dir (see module doc) into
    the trace, before the agent dir is removed. Links are copied as links, never followed.
    Never raises: a copy that fails leaves a .MISSING marker saying why (P6), and the run's
    own outcome stands."""
    sessions = agent_dir / AGENT_DIR_SESSIONS
    if not sessions.is_dir() or sessions.is_symlink():
        return
    try:
        shutil.copytree(sessions, children_dir / AGENT_DIR_SESSIONS_COPY, symlinks=True, dirs_exist_ok=True)
    except OSError as error:
        try:
            children_dir.mkdir(parents=True, exist_ok=True)
            marker = children_dir / f"{AGENT_DIR_SESSIONS_COPY}.MISSING"
            marker.write_text(f"could not copy the in-process child sessions from the agent dir: {error}\n")
        except OSError:
            pass


def read_session_entries(session_dir: Path) -> tuple[dict[str, Any], ...]:
    """Every entry of every session file under `session_dir`, nested directories included."""
    return tuple(entry for session in read_sessions(session_dir) for entry in session)


def read_sessions(directory: Path) -> tuple[tuple[dict[str, Any], ...], ...]:
    """One tuple of entries per session file under `directory`, at any depth, in path order."""
    return tuple(read_session_file(path) for path in session_paths(directory))


def session_paths(directory: Path) -> list[Path]:
    """Every session file under `directory`, at any depth, in path order; links are skipped."""
    paths = []
    for parent, _, names in os.walk(directory):  # never follows a linked directory
        paths += [Path(parent) / name for name in names if name.endswith(".jsonl")]
    return [path for path in sorted(paths) if path.is_file() and not path.is_symlink()]


def read_session_file(path: Path) -> tuple[dict[str, Any], ...]:
    return tuple(parse_events(path.read_text(encoding="utf-8", errors="replace")))


def errored(
    error_class: str, error: str, usage: Usage, wall_clock_s: float, load_report: LoadReport | None = None
) -> AgentResult:
    return AgentResult(
        status="errored",
        final_text="",
        usage=usage,
        wall_clock_s=wall_clock_s,
        error=error,
        error_class=error_class,
        load_report=load_report,
    )


def interpret_run(
    raw: RawRun,
    *,
    model: ModelSpec,
    extensions: Sequence[ExtensionFile],
    timeout_s: float,
    compaction_reserve_tokens: int = COMPACTION_RESERVE_TOKENS,
    team: TeamAnalysis | None = None,
) -> AgentResult:
    """Turn Pi's event stream, session files and stderr into one result.

    The checks run from "this run is not the experiment" to "the provider failed", so a run
    that broke P3 is never reported as an ordinary error. Every result carries a load report,
    except one from a Pi that stopped before loading anything (see load_report_of). Usage is
    every agent's: main's stream plus every child session (the gateway ledger, when there is
    one, still overrides it). A team run's result also carries its TeamRecord, whatever its
    outcome; the controller's team check (D13) reads it.
    """
    result = _interpret_run(raw, model=model, extensions=extensions, timeout_s=timeout_s,
                            compaction_reserve_tokens=compaction_reserve_tokens, team=team)  # fmt: skip
    if team is None:
        return result
    main_status = result.status if result.status == "completed" else (result.error_class or result.status)
    return replace(result, team=team.record(main_status, result.wall_clock_s))


def _interpret_run(
    raw: RawRun,
    *,
    model: ModelSpec,
    extensions: Sequence[ExtensionFile],
    timeout_s: float,
    compaction_reserve_tokens: int,
    team: TeamAnalysis | None,
) -> AgentResult:
    events = parse_events(raw.stdout)
    assistant_indexes = [
        index
        for index, event in enumerate(events)
        if event.get("type") == "message_end"
        and isinstance(event.get("message"), dict)
        and event["message"].get("role") == "assistant"
    ]
    assistant_messages = [events[index]["message"] for index in assistant_indexes]
    usage = sum((usage_of(message) for message in assistant_messages), Usage())
    input_rate, output_rate = token_rates(assistant_messages)
    usage += compaction_usage(
        raw.session_entries, input_rate=input_rate, output_rate=output_rate, reserve_tokens=compaction_reserve_tokens
    )
    for child in raw.child_sessions:
        # Never in main's stream: a helper's (or any child pi's) calls are only in its own session.
        usage += sum((usage_of(message) for message in session_assistant_messages(child)), Usage())
        usage += compaction_usage(child, input_rate=input_rate, output_rate=output_rate,
                                  reserve_tokens=compaction_reserve_tokens)  # fmt: skip
    wall_clock_s = raw.wall_clock_s
    tail = raw.stderr.strip()[-STDERR_TAIL_CHARS:] or "(no stderr)"
    report, report_is_evidence = load_report_of(raw, events, extensions)

    def failed(error_class: str, error: str) -> AgentResult:
        return errored(error_class, error, usage, wall_clock_s, report)

    mismatch = model_mismatch(events, assistant_messages, raw.session_entries, model, raw.child_sessions)
    if mismatch is not None:
        return failed("model_mismatch", mismatch)

    if raw.timed_out:
        return failed("timeout", f"Pi exceeded the {timeout_s:g}s time limit")

    if report_is_evidence:
        # The controller's own rule (hive.extensions.load_problem), so both always agree: a file
        # that did not load is harness_load_error, a throw during the run is extension_error.
        problem = load_problem([extension.relative for extension in extensions], report)
        if problem is not None:
            return failed(*problem)

    if team is not None and team.load_failures:
        # Helpers load only HIVE's runtime (D9), so a helper that could not load it is a run that
        # did not run as built, not a failed subtask the parent could have handled (D11).
        failures = "; ".join(f"helper {agent_id}: {detail}" for agent_id, detail in team.load_failures)
        return failed("harness_load_error", f"a helper could not load HIVE's team runtime: {failures}")

    if raw.returncode is not None and raw.returncode < 0:
        killed_by = signal_name(-raw.returncode)
        return failed("agent_error", f"Pi was killed by {killed_by} before the run ended. stderr: {tail}")

    if not assistant_messages:
        return failed("agent_error", f"Pi produced no assistant message. stderr: {tail}")

    last = assistant_messages[-1]
    stop_reason = last.get("stopReason")
    if stop_reason in ("error", "aborted"):
        message = str(last.get("errorMessage") or f"Pi stopped with stopReason={stop_reason}")
        return failed("quota" if QUOTA_PATTERN.search(message) else "provider_error", message)

    ended = any(event.get("type") == "agent_end" for event in events[assistant_indexes[-1] + 1 :])
    if not ended:
        message = f"Pi exited (code {raw.returncode}) with no agent_end after its last message. stderr: {tail}"
        return failed("agent_error", message)

    if stop_reason in COMPLETED_STOP_REASONS:
        final_text = text_of(last)
    else:
        # A tool may end the run instead of the model (terminate: true); then it gives the answer.
        tool_answer = terminating_tools_text(events, assistant_indexes[-1]) if stop_reason == TOOL_USE_STOP_REASON else None
        if tool_answer is None:
            message = f"Pi's run ended on stopReason={stop_reason!r}, not on the model's final reply or a terminating tool"
            return failed("agent_error", message)
        final_text = tool_answer

    return AgentResult(
        status="completed", final_text=final_text, usage=usage, wall_clock_s=wall_clock_s, load_report=report
    )


def terminating_tools_text(events: Sequence[Mapping[str, Any]], last_assistant_index: int) -> str | None:
    """The answer of a run a tool ended (`terminate: true`), or None if no tool ended it.

    Pi stops after a tool batch only when every result in it says terminate (pi-agent-core
    agent-loop.js shouldTerminateToolBatch), and only `tool_execution_end.result` carries the
    flag. So every tool call of the last assistant message must have such an event. The answer
    is the text of the batch's tool-result messages, in order: what Pi saved, after any
    message_end rewrite.
    """
    message = events[last_assistant_index]["message"]
    content = message.get("content")
    call_ids = [
        block.get("id") for block in (content if isinstance(content, list) else []) if isinstance(block, dict)
        and block.get("type") == "toolCall"
    ]  # fmt: skip
    later = events[last_assistant_index + 1 :]
    terminating = {
        event.get("toolCallId")
        for event in later
        if event.get("type") == "tool_execution_end"
        and isinstance(event.get("result"), dict)
        and event["result"].get("terminate") is True
    }
    if not call_ids or not set(call_ids) <= terminating:
        return None
    results = [
        event["message"]
        for event in later
        if event.get("type") == "message_end"
        and isinstance(event.get("message"), dict)
        and event["message"].get("role") == "toolResult"
        and event["message"].get("toolCallId") in call_ids
    ]
    return "\n".join(text_of(result) for result in results)


def model_mismatch(
    events: Sequence[Mapping[str, Any]],
    assistant_messages: Sequence[Mapping[str, Any]],
    session_entries: Sequence[Mapping[str, Any]],
    model: ModelSpec,
    child_sessions: Sequence[Sequence[Mapping[str, Any]]] = (),
) -> str | None:
    """Why this run, or any child agent it started, did not use the experiment's model and
    thinking level, or None (P3)."""
    expected = (model.provider, model.id)
    for message in assistant_messages:
        used = (message.get("provider"), message.get("model"))
        if used != expected:
            return f"Pi answered with {used[0]}/{used[1]} but the experiment fixed {model.qualified}"

    for entry in session_entries:
        if entry.get("type") == "model_change" and (entry.get("provider"), entry.get("modelId")) != expected:
            return (
                f"the session switched to {entry.get('provider')}/{entry.get('modelId')} "
                f"but the experiment fixed {model.qualified}"
            )

    # A fresh session records its starting level once (sdk.js), clamped to what the model
    # supports; any later entry, or a live thinking_level_changed event, is a mid-run change.
    thinking_entries = [entry for entry in session_entries if entry.get("type") == "thinking_level_change"]
    changed_events = [event for event in events if event.get("type") == "thinking_level_changed"]
    if len(thinking_entries) > 1 or changed_events:
        level = changed_events[-1].get("level") if changed_events else thinking_entries[-1].get("thinkingLevel")
        return f"the thinking level was changed mid-run to {level!r}; the experiment fixes it"
    # A child records the level it started at too; the same model clamps the same request the
    # same way, so every child's level must be the one this run started at.
    started_at = thinking_entries[0].get("thinkingLevel") if thinking_entries else None
    for child in child_sessions:
        problem = child_session_mismatch(child, model, started_at)
        if problem is not None:
            return problem
    return None


def child_session_mismatch(
    entries: Sequence[Mapping[str, Any]], model: ModelSpec, started_at: str | None
) -> str | None:
    expected = (model.provider, model.id)
    for entry in entries:
        message = entry.get("message")
        if entry.get("type") == "model_change" and (entry.get("provider"), entry.get("modelId")) != expected:
            return (
                f"a child agent's session ran on {entry.get('provider')}/{entry.get('modelId')} "
                f"but the experiment fixed {model.qualified}"
            )
        if entry.get("type") == "message" and isinstance(message, dict) and message.get("role") == "assistant":
            used = (message.get("provider"), message.get("model"))
            if used != expected:
                return f"a child agent answered with {used[0]}/{used[1]} but the experiment fixed {model.qualified}"
    levels = [entry.get("thinkingLevel") for entry in entries if entry.get("type") == "thinking_level_change"]
    changed = next((level for level in levels if level != (started_at or levels[0])), None)
    if changed is not None:
        return f"a child agent ran at thinking level {changed!r}; the experiment fixes it"
    return None


def load_report_of(
    raw: RawRun, events: Sequence[Mapping[str, Any]], extensions: Sequence[ExtensionFile]
) -> tuple[LoadReport | None, bool]:
    """What this run loaded, and whether that is evidence about the extensions at all.

    Pi has no positive load report, but it exits at startup when any `-e` file fails to load,
    so a run that got as far as its session header loaded them all (see module doc). There is
    no evidence when Pi stopped before the run for a reason that names no extension (no model,
    a bad flag, a timeout before the header): then the report is None, as for a Pi that never
    started, and the run's failure is Pi's, not the candidate's. The controller keeps an
    errored run's own class when it has no report (hive.extensions.load_problem).
    """
    stderr = ANSI_ESCAPE.sub("", raw.stderr)
    by_path = extension_paths(extensions)
    load_errors = startup_load_errors(stderr)
    runtime_errors = list(runtime_errors_of(stderr, by_path))
    started = any(event.get("type") in ("session", "agent_start") for event in events)
    crashed_in = crash_named_files(stderr, raw.returncode, extensions)

    if load_errors:
        named = {by_path[path].relative: message for path, message in load_errors.items() if path in by_path}
        unattributed = "; ".join(message for path, message in load_errors.items() if path not in by_path)
        others = "Pi exits at startup when any extension fails to load, so this one never ran"
        if unattributed:
            others += f" (failures Pi reported: {unattributed})"
        loads = [
            ExtensionLoad(e.relative, loaded=False, error=load_failure_text(e, named[e.relative]))
            if e.relative in named
            else unknown_load(e, others)
            for e in extensions
        ]
        return LoadReport(tuple(loads), tuple(runtime_errors)), True
    if started:
        crash_detail = f"Pi crashed (exit code {raw.returncode}): {stderr.strip()[-STDERR_TAIL_CHARS:]}"
        runtime_errors += [f"{extension.relative}: {crash_detail}" for extension in crashed_in]
        loads = [ExtensionLoad(e.relative, loaded=True, registered=e.registered) for e in extensions]
        return LoadReport(tuple(loads), tuple(runtime_errors)), True
    if crashed_in:
        crash_detail = f"Pi crashed at startup (exit code {raw.returncode}): {stderr.strip()[-STDERR_TAIL_CHARS:]}"
        loads = [
            ExtensionLoad(e.relative, loaded=False, error=crash_detail)
            if e in crashed_in
            else unknown_load(e, "Pi crashed at startup in another extension")
            for e in extensions
        ]
        return LoadReport(tuple(loads), tuple(runtime_errors)), True
    return None, False


def load_failure_text(extension: ExtensionFile, message: str) -> str:
    if extension.relative.startswith(HIVE_EXTENSION_PREFIX):
        # Not candidate code: say so, or a reader would look for the bug in the candidate.
        return f"HIVE's team runtime ({extension.path.name}, HIVE's own code) could not be loaded: {message}"
    return f"failed to load: {message}"


def unknown_load(extension: ExtensionFile, why: str) -> ExtensionLoad:
    return ExtensionLoad(extension.relative, loaded=False, error=f"unknown: {why}")


def extension_paths(extensions: Sequence[ExtensionFile]) -> dict[str, ExtensionFile]:
    """Every form in which Pi may name an extension: the path as given and its resolved form
    (/tmp vs /private/tmp), so attribution doesn't depend on how the path was spelled."""
    paths: dict[str, ExtensionFile] = {}
    for extension in extensions:
        paths[str(extension.path)] = extension
        paths.setdefault(str(extension.path.resolve()), extension)
    return paths


def startup_load_errors(stderr: str) -> dict[str, str]:
    """Pi's `Failed to load extension "<path>": <error>` diagnostics, by path. The loader's error
    (a syntax error with its code frame, say) can span lines; it runs to the next diagnostic."""
    errors: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in stderr.splitlines():
        match = LOAD_ERROR_LINE.search(line)
        if match:
            current = errors.setdefault(match.group(1), [])
            current.append(match.group(2))
        elif DIAGNOSTIC_START.match(line):
            current = None
        elif current is not None:
            current.append(line)
    return {path: "\n".join(parts).strip()[:STDERR_TAIL_CHARS] for path, parts in errors.items()}


def runtime_errors_of(stderr: str, by_path: Mapping[str, ExtensionFile]) -> Iterator[str]:
    """`Extension error (<path>): <error>` lines, as "<candidate path>: <error>". A path that is
    no candidate file is kept as Pi printed it: the throw still happened."""
    for line in stderr.splitlines():
        if not line.startswith(RUNTIME_ERROR_PREFIX):
            continue
        # Match known paths first: a path may itself contain "): ".
        known = next((path for path in by_path if line.startswith(f"{RUNTIME_ERROR_PREFIX}{path}): ")), None)
        if known is not None:
            yield f"{by_path[known].relative}: {line[len(RUNTIME_ERROR_PREFIX) + len(known) + 3 :]}"
        elif (match := RUNTIME_ERROR_LINE.match(line)) is not None:
            yield f"{match.group(1)}: {match.group(2)}"


def crash_named_files(
    stderr: str, returncode: int | None, extensions: Sequence[ExtensionFile]
) -> list[ExtensionFile]:
    """Candidate extensions named in the stack trace of a Pi that exited abnormally: code that
    threw outside any handler Pi catches (a timer, an unawaited promise) and took Node down."""
    if returncode in (None, 0):
        return []
    # Pi's own extension-error lines name the file too, but they are handled throws, not crashes.
    trace = "\n".join(line for line in stderr.splitlines() if not line.startswith(RUNTIME_ERROR_PREFIX))
    return [e for e in extensions if any(form in trace for form in crash_forms(e))]


def crash_forms(extension: ExtensionFile) -> tuple[str, ...]:
    """How a stack trace names code of this extension: a file by its path, a package by any
    path inside it (so `extensions/guard/` never matches `extensions/guard2.ts`)."""
    paths = (str(extension.path), str(extension.path.resolve()))
    return tuple(f"{path}{os.sep}" for path in paths) if extension.is_package else paths


def signal_name(signum: int) -> str:
    try:
        return signal.Signals(signum).name
    except ValueError:
        return f"signal {signum}"


# --- a team run's trace (tasks/pi-team-topologies.md §5 Adapter, D13) -----------------------
#
# HIVE's runtime leaves one record log per process (team/log-<agent>.jsonl: spawn, end, refused,
# message) and each helper's session, event stream and stderr in children/<id>/. Every file is in
# the writable trace, so nothing here is trusted beyond what it can be checked against: a record
# names a helper only in the "<role>-<n>" form of a role the plan has, files are read without
# following links, and nothing is written through one. The hard limits are checked by the
# controller after the run (hive.evaluate, D13); this side reports what it finds.


def team_runtime_extension(plan: TeamPlan) -> ExtensionFile:
    """HIVE's team runtime as main loads it (`-e`), named hive:team in the load report."""
    tools = tuple(f"tool:{tool}" for tool in plan.main.tools if tool in TEAM_TOOLS)
    return ExtensionFile(relative=TEAM_RUNTIME_EXTENSION, path=plan.runtime, registered=tools)


def read_team_log(team_dir: Path) -> tuple[dict[str, Any], ...]:
    """Every record of every team/log-<agent>.jsonl, in file then line order, each with
    `logged_by`: the agent whose process wrote that file."""
    if not team_dir.is_dir() or team_dir.is_symlink():
        return ()
    records = []
    for path in sorted(team_dir.iterdir()):
        match = TEAM_LOG_FILE.match(path.name)
        if match is None or path.is_symlink() or not path.is_file():
            continue
        records += [{**record, "logged_by": match.group(1)}
                    for record in parse_events(path.read_text(encoding="utf-8", errors="replace"))]  # fmt: skip
    return tuple(records)


def read_child_stderr(children_dir: Path) -> dict[str, str]:
    """The tail of each helper's children/<id>/stderr.txt, by id."""
    tails: dict[str, str] = {}
    if not children_dir.is_dir() or children_dir.is_symlink():
        return tails
    for child in sorted(children_dir.iterdir()):
        path = child / CHILD_STDERR_FILE
        if not HELPER_ID.match(child.name) or child.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        with open(path, "rb") as handle:
            handle.seek(max(0, path.stat().st_size - 4 * STDERR_TAIL_CHARS))
            tails[child.name] = handle.read().decode(errors="replace")
    return tails


def session_assistant_messages(entries: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The assistant messages a session file recorded."""
    return [
        entry["message"]
        for entry in entries
        if entry.get("type") == "message"
        and isinstance(entry.get("message"), dict)
        and entry["message"].get("role") == "assistant"
    ]


def token_class(message: Mapping[str, Any]) -> str:
    """coordination (it called tools, all of them team tools), work (it called any other tool)
    or answer (it called none)."""
    content = message.get("content")
    names = [block.get("name") for block in (content if isinstance(content, list) else [])
             if isinstance(block, dict) and block.get("type") == "toolCall"]  # fmt: skip
    if not names:
        return "answer"
    return "coordination" if all(name in TEAM_TOOLS for name in names) else "work"


def token_classes(messages: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    tokens = dict.fromkeys(TOKEN_CLASSES, 0)
    for message in messages:
        usage = usage_of(message)
        tokens[token_class(message)] += (usage.input_tokens + usage.output_tokens + usage.cache_read_tokens
                                         + usage.cache_write_tokens)  # fmt: skip
    return tokens


@dataclass(frozen=True)
class HelperTrace:
    """One helper the runtime started, as its records and its own sessions show it."""

    id: str  # its label, "<role>-<n>": what its model calls carried
    role: str
    parent: str
    parent_tool_call_id: str | None
    depth: int
    mode: str | None
    status: str  # its end record's, or "no_end_record" (killed with its parent, say)
    stop_reason: str | None
    turns: int | None
    wall_clock_s: float | None
    result_chars: int | None
    truncated: bool | None
    sessions: tuple[str, ...]  # trace-relative; empty when its trace is missing
    usage: Usage  # from its sessions (Pi's own accounting; the gateway ledger is authoritative)
    tokens: Mapping[str, int]  # by token class
    blocked_s: float = 0.0  # time it waited on helpers it delegated to (its delegate children's spans)


@dataclass(frozen=True)
class TeamAnalysis:
    """What a team run's trace shows, before the run's own verdict is known."""

    plan: TeamPlan
    helpers: tuple[HelperTrace, ...]  # in the order they started
    main_usage: Usage
    main_tokens: Mapping[str, int]
    refusals: tuple[Mapping[str, str], ...]  # {"agent", "reason"} and "to" when it named a role
    messages: int
    missing: tuple[str, ...]  # helpers with a spawn record and no session file
    unregistered: tuple[str, ...]  # trace-relative session files no helper accounts for
    load_failures: tuple[tuple[str, str], ...]  # (helper id, why) for each load_failed helper
    main_blocked_s: float = 0.0
    # How long main's shutdown waited on standing peers after it had answered (its "shutdown"
    # record); counted in the trial's wall clock. None when main logged none.
    entry_shutdown_wait_s: float | None = None
    tampered: tuple[str, ...] = ()  # locked settings changed during the run (locked_settings_changes)

    def tokens(self, kind: str) -> int:
        return self.main_tokens[kind] + sum(helper.tokens[kind] for helper in self.helpers)

    def record(self, main_status: str, main_wall_clock_s: float) -> TeamRecord:
        main = TeamAgent(ENTRY_AGENT, ENTRY_AGENT, None, 0, main_status, main_wall_clock_s, self.main_blocked_s)
        helpers = tuple(TeamAgent(helper.id, helper.role, helper.parent, helper.depth, helper.status,
                                  helper.wall_clock_s, helper.blocked_s) for helper in self.helpers)  # fmt: skip
        return TeamRecord(
            shape=self.plan.shape,
            agents=(main, *helpers),
            coordination_tokens=self.tokens("coordination"),
            work_tokens=self.tokens("work"),
            answer_tokens=self.tokens("answer"),
            messages=self.messages,
            refusals=tuple(f"{refusal['agent']}: {refusal['reason']}" for refusal in self.refusals),
            max_agents=self.plan.limits.max_agents_total,
            missing=self.missing,
            unregistered=self.unregistered,
            tampered=self.tampered,
        )


def analyze_team(raw: RawRun, plan: TeamPlan) -> TeamAnalysis:
    """Read a team run's records and sessions into per-agent traces, token classes, refusals,
    the helpers whose trace is missing and the sessions no helper accounts for."""
    roles = {role.name for role in plan.roles}
    spawns: dict[str, Mapping[str, Any]] = {}
    ends: dict[str, Mapping[str, Any]] = {}
    refusals: list[Mapping[str, str]] = []
    messages = 0
    shutdown_wait_s = None
    for record in raw.team_log:
        event = record.get("event")
        if event == "shutdown" and record.get("logged_by") == ENTRY_AGENT and is_finite_count(record.get("waited_ms")):
            shutdown_wait_s = number(record["waited_ms"]) / 1000
        if event == "spawn" and is_helper_spawn(record, roles):
            spawns.setdefault(record["id"], record)
        elif event == "end" and isinstance(record.get("id"), str):
            ends.setdefault(record["id"], record)
        elif event == "refused" and isinstance(record.get("reason"), str):
            to = record.get("to")
            refusals.append({"agent": record["logged_by"], "reason": record["reason"],
                             **({"to": to} if isinstance(to, str) and to else {})})  # fmt: skip
        elif event == "message":
            messages += 1

    sessions: dict[str, list[tuple[str, Sequence[Mapping[str, Any]]]]] = {}
    unregistered = []
    for relative, entries in zip(raw.child_session_paths, raw.child_sessions, strict=True):
        owner, separator, _ = relative.partition("/")
        if separator and owner in spawns:
            sessions.setdefault(owner, []).append((f"{CHILDREN_TRACE_DIR}/{relative}", entries))
        else:
            unregistered.append(f"{CHILDREN_TRACE_DIR}/{relative}")

    def blocked_s(parent: str) -> float:
        """The union of the spans (spawn to end, on the shared monotonic clock) of the helpers
        `parent` delegated to: the time it waited in delegate rather than working."""
        spans = sorted((number(spawn.get("mono_ms")), number(ends[agent_id].get("mono_ms")))
                       for agent_id, spawn in spawns.items()
                       if spawn["parent"] == parent and spawn.get("mode") == "delegate" and agent_id in ends
                       and is_finite_count(spawn.get("mono_ms")) and is_finite_count(ends[agent_id].get("mono_ms")))  # fmt: skip
        total, reached = 0.0, -math.inf
        for start, end in spans:
            start = max(start, reached)
            if end > start:
                total += end - start
                reached = end
        return total / 1000

    helpers = []
    for spawn in sorted(spawns.values(), key=lambda record: (number(record.get("mono_ms")), record["id"])):
        agent_id = spawn["id"]
        end = ends.get(agent_id, {})
        own = sessions.get(agent_id, [])
        own_messages = [message for _, entries in own for message in session_assistant_messages(entries)]
        wall_ms = end.get("wall_ms")
        helpers.append(HelperTrace(
            id=agent_id,
            role=spawn["role"],
            parent=spawn["parent"],
            parent_tool_call_id=text_or_none(spawn.get("parent_tool_call_id")),
            depth=spawn["depth"],
            mode=text_or_none(spawn.get("mode")),
            status=end["status"] if isinstance(end.get("status"), str) else "no_end_record",
            stop_reason=text_or_none(end.get("stop_reason")),
            turns=count_or_none(end.get("turns")),
            wall_clock_s=number(wall_ms) / 1000 if is_finite_count(wall_ms) else None,
            result_chars=count_or_none(end.get("result_chars")),
            truncated=end.get("truncated") if isinstance(end.get("truncated"), bool) else None,
            sessions=tuple(path for path, _ in own),
            usage=sum((usage_of(message) for message in own_messages), Usage()),
            tokens=token_classes(own_messages),
            blocked_s=blocked_s(agent_id),
        ))  # fmt: skip

    main_messages = [event["message"] for event in parse_events(raw.stdout)
                     if event.get("type") == "message_end" and isinstance(event.get("message"), dict)
                     and event["message"].get("role") == "assistant"]  # fmt: skip
    return TeamAnalysis(
        plan=plan,
        helpers=tuple(helpers),
        main_usage=sum((usage_of(message) for message in main_messages), Usage()),
        main_tokens=token_classes(main_messages),
        refusals=tuple(refusals),
        messages=messages,
        missing=tuple(helper.id for helper in helpers if not helper.sessions),
        unregistered=tuple(unregistered),
        load_failures=tuple((helper.id, helper_load_failure(raw.child_stderr.get(helper.id, "")))
                            for helper in helpers if helper.status == "load_failed"),  # fmt: skip
        main_blocked_s=blocked_s(ENTRY_AGENT),
        entry_shutdown_wait_s=shutdown_wait_s,
    )


def is_helper_spawn(record: Mapping[str, Any], roles: set[str]) -> bool:
    """A spawn record that names a helper of this plan, in the only form the runtime writes."""
    agent_id, role, parent, depth = record.get("id"), record.get("role"), record.get("parent"), record.get("depth")
    match = HELPER_ID.match(agent_id) if isinstance(agent_id, str) else None
    return (
        match is not None
        and match.group(1) == role
        and role in roles
        and isinstance(parent, str)
        and (parent == ENTRY_AGENT or HELPER_ID.match(parent) is not None)
        and is_count(depth)
        and depth >= 1
    )


def helper_load_failure(stderr: str) -> str:
    """What a helper that could not load an extension printed about it."""
    match = next((m for line in ANSI_ESCAPE.sub("", stderr).splitlines() if (m := LOAD_ERROR_LINE.search(line))), None)
    if match is not None:
        return f"{match.group(1)}: {match.group(2)}"
    return stderr.strip()[-STDERR_TAIL_CHARS:] or "(no stderr)"


def write_team_files(trace_dir: Path, team: TeamAnalysis, result: AgentResult) -> None:
    """A .MISSING marker for each helper whose trace is missing (P6), and team_summary.json.
    Never raises: the run's outcome stands whatever happens to its records."""
    for helper in team.helpers:
        if not helper.sessions:
            write_trace_file(
                trace_dir / CHILDREN_TRACE_DIR / f"{helper.id}{MISSING_SUFFIX}",
                f"no session file for helper {helper.id} (role {helper.role}, started by {helper.parent} at depth "
                f"{helper.depth}); its end record says status {helper.status}\n",
            )
    summary = team_summary(trace_dir, team, result)
    write_trace_file(trace_dir / TEAM_SUMMARY_FILE, json.dumps(summary, indent=2) + "\n")


def team_summary(trace_dir: Path, team: TeamAnalysis, result: AgentResult) -> dict[str, Any]:
    """team_summary.json: who ran, how each ended, what each spent and on what, and what the
    post-run checks found."""
    main_status = result.team.agents[0].status if result.team is not None else result.status
    main = {
        "id": ENTRY_AGENT, "role": ENTRY_AGENT, "parent": None, "parent_tool_call_id": None, "depth": 0,
        "mode": None, "status": main_status, "stop_reason": None, "turns": None,
        "wall_clock_s": result.wall_clock_s, "result_chars": None, "truncated": None,
        "sessions": [path.relative_to(trace_dir).as_posix() for path in session_paths(trace_dir / SESSION_TRACE_DIR)],
        "usage": asdict(team.main_usage), "tokens": dict(team.main_tokens),
    }  # fmt: skip
    helpers = [{**asdict(helper), "sessions": list(helper.sessions), "usage": asdict(helper.usage),
                "tokens": dict(helper.tokens)} for helper in team.helpers]  # fmt: skip
    return {
        "schema": 1,
        "shape": team.plan.shape,
        "agents_spawned": len(team.helpers),
        "max_depth": max((helper.depth for helper in team.helpers), default=0),
        "limits": asdict(team.plan.limits),
        "agents": [main, *helpers],
        "token_classes": {kind: team.tokens(kind) for kind in TOKEN_CLASSES} | {"basis": TOKEN_CLASS_BASIS},
        "messages": team.messages,
        "refusals": [dict(refusal) for refusal in team.refusals],
        "missing": list(team.missing),
        "unregistered": list(team.unregistered),
        "entry_shutdown_wait_s": team.entry_shutdown_wait_s,
        "tampered": list(team.tampered),
    }


def locked_settings_changes(agent_dir: Path, workdir: Path, settings: Mapping[str, Any]) -> tuple[str, ...]:
    """What an agent changed during a team run in the settings later helpers start with: a
    project settings file in the working directory (Pi reads it over the agent dir's, and the run
    refused to start with one), or a key HIVE wrote into the agent dir's settings.json. Keys Pi
    adds on its own are not HIVE's, so they are not compared."""
    changes = []
    if (workdir / PROJECT_SETTINGS).exists():
        changes.append(f"{PROJECT_SETTINGS.as_posix()} in the working directory")
    path = agent_dir / SETTINGS_FILE
    try:
        written = json.loads(path.read_text(encoding="utf-8")) if not path.is_symlink() else None
    except (OSError, ValueError):
        written = None
    if not isinstance(written, dict):
        changes.append(f"the agent dir's {SETTINGS_FILE} (unreadable or replaced)")
    else:
        changed = sorted(key for key, value in settings.items() if written.get(key) != value)
        if changed:
            changes.append(f"the agent dir's {SETTINGS_FILE}: {', '.join(changed)}")
    return tuple(changes)


def write_trace_file(path: Path, text: str) -> None:
    """Write a file HIVE owns into the trace, which the agent could write too: never through a
    link it left there. Never raises."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.parent.is_symlink():
            return
        if path.is_symlink():
            path.unlink()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        pass


def text_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def count_or_none(value: Any) -> int | None:
    return value if is_count(value) else None


def is_finite_count(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value >= 0


def without_message_updates(stdout: bytes) -> bytes:
    """Pi's JSON stream without its per-token message_update events; every other line, JSON or
    not, kept byte for byte and in order."""
    lines = stdout.split(b"\n")
    pieces = [line + b"\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
    return b"".join(piece for piece in pieces if not is_message_update(piece))


def is_message_update(line: bytes) -> bool:
    if b'"message_update"' not in line:  # cheap test first: most lines are not
        return False
    try:
        event = json.loads(line)
    except ValueError:  # a truncated line, or not JSON at all: keep it
        return False
    return isinstance(event, dict) and event.get("type") == "message_update"


def parse_events(stdout: str) -> list[dict[str, Any]]:
    events = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue  # a truncated or non-JSON line must not cost the whole trial
        if isinstance(event, dict):
            events.append(event)
    return events


def text_of(message: Mapping[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        block["text"]
        for block in content
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
    )


def usage_of(message: Mapping[str, Any]) -> Usage:
    """One message's usage as Pi reports it, priced from Pi's own model table, not from
    `[model] prices`. Not authoritative: on a gateway run the ledger overrides it (module doc)."""
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return Usage()
    cost = usage.get("cost")
    return Usage(
        input_tokens=int(number(usage.get("input"))),
        output_tokens=int(number(usage.get("output"))),
        cache_read_tokens=int(number(usage.get("cacheRead"))),
        cache_write_tokens=int(number(usage.get("cacheWrite"))),
        cost_usd=number(cost.get("total")) if isinstance(cost, dict) else 0.0,
    )


def token_rates(assistant_messages: Sequence[Mapping[str, Any]]) -> tuple[float, float]:
    """(USD per input token, USD per output token), from what Pi charged this run's own messages.
    Pi prices every call from the configured model, so its summary call costs the same rates."""
    totals = {"input": [0.0, 0.0], "output": [0.0, 0.0]}  # kind -> [tokens, dollars]
    for message in assistant_messages:
        usage = message.get("usage")
        cost = usage.get("cost") if isinstance(usage, dict) else None
        if not isinstance(cost, dict):
            continue
        for kind, total in totals.items():
            tokens, dollars = number(usage.get(kind)), number(cost.get(kind))
            if tokens > 0:
                total[0] += tokens
                total[1] += dollars
    (input_tokens, input_dollars), (output_tokens, output_dollars) = totals["input"], totals["output"]
    input_rate = input_dollars / input_tokens if input_tokens else 0.0
    output_rate = output_dollars / output_tokens if output_tokens else 0.0
    return input_rate, output_rate


def compaction_usage(
    session_entries: Sequence[Mapping[str, Any]],
    *,
    input_rate: float,
    output_rate: float,
    reserve_tokens: int = COMPACTION_RESERVE_TOKENS,
) -> Usage:
    """An upper-bound estimate of compaction's summary calls, which Pi makes but never reports.

    Each `compaction` entry in the session file is one compaction. Unless an extension supplied
    the summary (`fromHook`), Pi made one summary call, or two for a split turn, over at most
    the context it recorded (`tokensBefore`), each capped at its maximum output. A compaction
    cut short (a timeout mid-summary) writes no entry, so its call is not counted. The caps
    scale with the run's compaction.reserveTokens.
    """
    summary_max_output = int(COMPACTION_SUMMARY_SHARE * reserve_tokens)
    turn_prefix_max_output = int(COMPACTION_TURN_PREFIX_SHARE * reserve_tokens)
    total = Usage()
    for entry in session_entries:
        if entry.get("type") != "compaction" or entry.get("fromHook") is True:
            continue
        input_tokens = int(number(entry.get("tokensBefore")))
        output_tokens = summary_max_output
        if SPLIT_TURN_SUMMARY_MARKER in str(entry.get("summary", "")):
            output_tokens += turn_prefix_max_output
        total += Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=input_tokens * input_rate + output_tokens * output_rate,
        )
    return total


def number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)
