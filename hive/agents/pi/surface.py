"""Pi 0.75.3's whole customization surface, classified (tasks/full-framework-surface.md).

Every settings.json key (dotted to its leaves), every CLI flag, every environment variable Pi
reads, every `pi.on` event and every `pi.*` method is one entry: `expose` (where a candidate
sets it), `lock` (the principle that requires it) or `irrelevant` (why it can't matter in a
headless `pi --mode json -p` run). tests/test_pi_surface.py enumerates the installed Pi and
fails on anything this table leaves out, and checks that VALVES.md lists every lock.

Sources: dist/core/settings-manager.{d.ts,js} (keys and defaults), dist/cli/args.js (flags),
dist/config.js and `process.env.PI_*` across the three packages (environment),
dist/core/extensions/types.d.ts `ExtensionAPI` (events and methods).
"""

from __future__ import annotations

from hive.agents.surface import Surface, SurfaceEntry

# The settings.json keys a candidate may set, as dotted paths, with what each accepts. The
# adapter validates against this, so the allowlist and the classification can't disagree.
SETTINGS_FILE_KEYS = (
    "compaction.enabled",
    "compaction.reserveTokens",
    "compaction.keepRecentTokens",
    "steeringMode",
    "followUpMode",
    "shellCommandPrefix",
    "shellPath",
    "images.autoResize",
    "images.blockImages",
)

_UI = "TUI only; print mode never reads it"
_EXTRA_PATHS = (
    "isolation: extra resource paths would load files validate never saw; the candidate's own are passed "
    "explicitly. Pinned empty"
)
_SESSION = "run: each task is one fresh session whose file is the trial's trace (P6)"
_DISCOVERY = (
    "isolation: discovery from the user's and the project's Pi config is off; the candidate's own "
    "resources are passed explicitly"
)


def _settings() -> tuple[SurfaceEntry, ...]:
    exposed = tuple(SurfaceEntry(key, "expose", "settings.json") for key in SETTINGS_FILE_KEYS)
    locked = (
        ("defaultProvider", "P3: the experiment's provider; HIVE writes it"),
        ("defaultModel", "P3: the experiment's model; HIVE writes it, so a child agent that names no model gets it too"),
        ("defaultThinkingLevel", "P3: the experiment's reasoning effort; HIVE writes it"),
        ("enabledModels", "P3: the model scope; HIVE writes it empty"),
        ("thinkingBudgets.minimal", "P3: a thinking budget is reasoning effort; pinned to pi-ai's default 1024"),
        ("thinkingBudgets.low", "P3: a thinking budget is reasoning effort; pinned to pi-ai's default 2048"),
        ("thinkingBudgets.medium", "P3: a thinking budget is reasoning effort; pinned to pi-ai's default 8192"),
        ("thinkingBudgets.high", "P3: a thinking budget is reasoning effort; pinned to pi-ai's default 16384"),
        ("retry.enabled", "P12: every retry is a billed call; pinned to Pi's default (true)"),
        ("retry.maxRetries", "P12: every retry is a billed call; pinned to Pi's default (3)"),
        ("retry.baseDelayMs", "run: retry backoff belongs to the experiment; pinned to Pi's default (2000)"),
        ("retry.provider.timeoutMs", "run: the provider timeout belongs to the experiment; left at the SDK default"),
        ("retry.provider.maxRetries", "P12: SDK retries are billed calls; left at the SDK default"),
        ("retry.provider.maxRetryDelayMs", "run: retry backoff belongs to the experiment; pinned to Pi's default (60000)"),
        ("transport", "isolation: every request must be an HTTP call the model gateway can see; pinned to sse"),
        ("packages", "isolation: npm and git packages need the network and aren't pinned (P13); pinned empty"),
        ("extensions", _EXTRA_PATHS),
        ("skills", _EXTRA_PATHS),
        ("prompts", _EXTRA_PATHS),
        ("themes", _EXTRA_PATHS),
        ("npmCommand", "isolation: package installs run host commands"),
        ("enableInstallTelemetry", "isolation: a network ping; pinned off"),
        ("sessionDir", _SESSION),
    )
    irrelevant = (
        ("lastChangelogVersion", _UI),
        ("theme", _UI),
        ("hideThinkingBlock", _UI),
        ("quietStartup", _UI),
        ("collapseChangelog", _UI),
        ("enableSkillCommands", "TUI autocomplete only; `/skill:<name>` expansion ignores it"),
        ("branchSummary.reserveTokens", "summaries of /tree navigation, which print mode never runs"),
        ("branchSummary.skipPrompt", "summaries of /tree navigation, which print mode never runs"),
        ("terminal.showImages", _UI),
        ("terminal.imageWidthCells", _UI),
        ("terminal.clearOnShrink", _UI),
        ("terminal.showTerminalProgress", _UI),
        ("doubleEscapeAction", _UI),
        ("treeFilterMode", _UI),
        ("editorPaddingX", _UI),
        ("autocompleteMaxVisible", _UI),
        ("showHardwareCursor", _UI),
        ("markdown.codeBlockIndent", _UI),
        ("warnings.anthropicExtraUsage", _UI),
    )
    return (
        exposed
        + tuple(SurfaceEntry(name, "lock", reason) for name, reason in locked)
        + tuple(SurfaceEntry(name, "irrelevant", reason) for name, reason in irrelevant)
    )


def _flags() -> tuple[SurfaceEntry, ...]:
    entries = (
        ("--system-prompt", "expose", "SYSTEM.md"),
        ("--append-system-prompt", "expose", "APPEND_SYSTEM.md"),
        ("--extension", "expose", "extensions/ (one -e per file or package)"),
        ("--skill", "expose", "skills/ (one --skill per skill directory or file)"),
        ("--prompt-template", "expose", "prompts/ (one --prompt-template per file)"),
        ("--tools", "expose", "[valves].tools"),
        ("--no-tools", "expose", "[valves].tools = []"),
        ("--no-builtin-tools", "expose", "[valves].tools: list only your extension tools"),
        ("--model", "lock", "P3: the experiment's model"),
        ("--models", "lock", "P3: the model scope"),
        ("--provider", "lock", "P3: the experiment's provider"),
        ("--thinking", "lock", "P3: the experiment's reasoning effort"),
        ("--api-key", "lock", "isolation: credentials; a gateway run's only key is the per-trial token"),
        ("--mode", "lock", "run: HIVE reads Pi's JSON event stream"),
        ("--print", "lock", "run: one prompt per task, then exit"),
        ("--offline", "lock", "run: no startup network calls"),
        ("--session-dir", "lock", _SESSION),
        ("--session", "lock", _SESSION),
        ("--continue", "lock", _SESSION),
        ("--resume", "lock", _SESSION),
        ("--fork", "lock", _SESSION),
        ("--no-session", "lock", _SESSION),
        ("--no-extensions", "lock", _DISCOVERY),
        ("--no-skills", "lock", _DISCOVERY),
        ("--no-prompt-templates", "lock", _DISCOVERY),
        ("--no-themes", "lock", _DISCOVERY),
        (
            "--no-context-files",
            "lock",
            "isolation: Pi would read AGENTS.md and CLAUDE.md from every ancestor of the task's working "
            "directory on the host; put that text in APPEND_SYSTEM.md instead",
        ),
        ("--theme", "irrelevant", _UI),
        ("--export", "irrelevant", "a utility that exports a session file and exits"),
        ("--list-models", "irrelevant", "a utility that lists models and exits"),
        ("--help", "irrelevant", "a utility that prints help and exits"),
        ("--version", "irrelevant", "a utility that prints the version and exits"),
        ("--verbose", "irrelevant", "startup output in interactive mode"),
        (
            "--<extension-flag>",
            "irrelevant",
            "values for pi.registerFlag flags: the candidate owns the extension code, so a flag adds "
            "nothing; HIVE passes none and getFlag returns the registered default",
        ),
    )
    return tuple(SurfaceEntry(name, status, reason) for name, status, reason in entries)


def _environment() -> tuple[SurfaceEntry, ...]:
    entries = (
        ("PI_CODING_AGENT_DIR", "lock", "isolation: a fresh agent dir per run, so the user's Pi config never applies"),
        ("PI_CODING_AGENT_SESSION_DIR", "lock", "run: child `pi` processes write their sessions into the trace (P6)"),
        ("PI_OFFLINE", "lock", "run: no startup network calls"),
        ("PI_SKIP_VERSION_CHECK", "lock", "run: no startup network calls"),
        ("PI_CACHE_RETENTION", "lock", "P12: long prompt-cache retention changes what a call costs"),
        ("PI_TELEMETRY", "lock", "isolation: a network ping"),
        ("PI_PACKAGE_DIR", "lock", "isolation: where Pi loads its own package files from"),
        ("PI_CODING_AGENT", "irrelevant", "Pi sets it for its own child processes; nothing reads it as config"),
        ("PI_SHARE_VIEWER_URL", "irrelevant", "session sharing, an interactive command"),
        ("PI_OAUTH_CALLBACK_HOST", "irrelevant", "interactive /login"),
        ("PI_HARDWARE_CURSOR", "irrelevant", _UI),
        ("PI_CLEAR_ON_SHRINK", "irrelevant", _UI),
        ("PI_DEBUG_REDRAW", "irrelevant", _UI),
        ("PI_TUI_DEBUG", "irrelevant", _UI),
        ("PI_TUI_WRITE_LOG", "irrelevant", _UI),
        ("PI_TIMING", "irrelevant", "startup timing diagnostics"),
        ("PI_STARTUP_BENCHMARK", "irrelevant", "startup benchmark diagnostics"),
    )
    return tuple(SurfaceEntry(name, status, reason) for name, status, reason in entries)


# Every event in ExtensionAPI's `on` overloads. Exposed events are hooked by extensions/ code.
EXPOSED_EVENTS = (
    "resources_discover", "session_start", "session_before_compact", "session_compact", "session_shutdown",
    "context", "before_provider_request", "after_provider_response", "before_agent_start", "agent_start",
    "agent_end", "turn_start", "turn_end", "message_start", "message_update", "message_end",
    "tool_execution_start", "tool_execution_update", "tool_execution_end", "tool_call", "tool_result", "input",
)  # fmt: skip
IRRELEVANT_EVENTS = {
    "session_before_switch": "fires only for command actions, which print mode never runs",
    "session_before_fork": "fires only for command actions, which print mode never runs",
    "session_before_tree": "fires only for command actions, which print mode never runs",
    "session_tree": "fires only for command actions, which print mode never runs",
    "model_select": "fires only when the model changes, which P3 forbids",
    "thinking_level_select": "fires only when the thinking level changes, which P3 forbids",
    "user_bash": "fires only for an interactive `!command`",
}


def _events() -> tuple[SurfaceEntry, ...]:
    return tuple(SurfaceEntry(f'pi.on("{event}")', "expose", "extensions/") for event in EXPOSED_EVENTS) + tuple(
        SurfaceEntry(f'pi.on("{event}")', "irrelevant", why) for event, why in IRRELEVANT_EVENTS.items()
    )


def _methods() -> tuple[SurfaceEntry, ...]:
    exposed = (
        "on", "registerTool", "sendMessage", "sendUserMessage", "appendEntry", "exec", "getActiveTools",
        "getAllTools", "setActiveTools", "getThinkingLevel", "getCommands", "events", "registerFlag", "getFlag",
    )  # fmt: skip
    locked = (
        ("setModel", "P3: switches the model"),
        ("setThinkingLevel", "P3: switches the reasoning effort"),
        ("registerProvider", "P3: reroutes or replaces the provider (base URL, models, stream function)"),
        ("unregisterProvider", "P3: removes the provider the experiment runs on"),
    )
    irrelevant = (
        ("registerCommand", "commands run only for a prompt that starts with `/`, and the task prompt is the suite's"),
        ("registerShortcut", _UI),
        ("registerMessageRenderer", _UI),
        ("setSessionName", "session metadata for the session picker"),
        ("getSessionName", "session metadata for the session picker"),
        ("setLabel", "session-tree bookmarks for /tree navigation"),
    )
    return (
        tuple(SurfaceEntry(f"pi.{name}", "expose", "extensions/") for name in exposed)
        + tuple(SurfaceEntry(f"pi.{name}", "lock", reason) for name, reason in locked)
        + tuple(SurfaceEntry(f"pi.{name}", "irrelevant", reason) for name, reason in irrelevant)
    )


# How HIVE runs a team's helpers (tasks/pi-team-topologies.md §3, §6). These are not Pi option
# names but the locked shape of the argv and models.json HIVE writes for every agent of a team.
_HELPER = "helper "
TEAM_SURFACE_NAMES = (
    f"{_HELPER}--no-extensions --no-skills --no-prompt-templates --no-themes --no-context-files",
    f"{_HELPER}--offline",
    f"{_HELPER}--thinking",
    f'{_HELPER}--system-prompt ""',
    f"{_HELPER}--no-session",
    "--mode rpc",
    "models.json headers",
)


def _team() -> tuple[SurfaceEntry, ...]:
    reasons = (
        "isolation: every helper gets main's discovery locks; it loads only HIVE's team runtime, and only "
        "when its role has out-edges (candidate extensions and skills apply to main only)",
        "run: no startup network calls, for every helper as for main",
        "P3: every helper runs at the experiment's reasoning effort and never gets --model; it inherits the "
        "locked defaultModel, and a helper on another model makes the trial model_mismatch",
        "isolation: every helper sits on Pi's stock prompt; its words are agents/<role>.md, passed as the "
        "append prompt, so arms differ only in role text",
        "run: never passed; every helper writes its session under the trace's children/ (P6), and HIVE "
        "checks it like main's",
        "run: peers are concurrent print-mode processes that talk through mailboxes; no agent runs in RPC mode",
        "P12: an x-hive-agent header labels every model call with the agent that made it, so the gateway "
        "attributes cost per agent",
    )
    return tuple(SurfaceEntry(name, "lock", reason) for name, reason in zip(TEAM_SURFACE_NAMES, reasons, strict=True))


PI_SURFACE = Surface(_settings() + _flags() + _environment() + _events() + _methods() + _team())
