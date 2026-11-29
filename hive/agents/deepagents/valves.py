"""The `[valves]` tables of a Deep Agents candidate: what each key may hold, and its stock default.

Controller side, stdlib only. `valve_problems` checks the tables on their own (keys, types and
ranges); checks that need the candidate's files too (extension and skill names, subagents) are in
adapter.py. `resolve_valves` turns valid tables into the plain JSON the runner builds from. A
default of None means "whatever deepagents picks", so a candidate that sets nothing runs stock.

TOML has no null, so a limit that deepagents switches off with None is switched off here with
`false`. Context sizes are `[kind, value]` pairs, as deepagents' `ContextSize` tuples: kind
"tokens" or "messages" with a positive integer, or "fraction" (of the model's context window)
with a number in (0, 1].
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

# deepagents' FilesystemMiddleware tools (FsToolName), the subagent tool, and the tools of the
# middleware the runner adds on request: TodoListMiddleware and SummarizationToolMiddleware.
FILESYSTEM_TOOLS = ("ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute")
SUBAGENT_TOOL = "task"
TODO_TOOL = "write_todos"
COMPACT_TOOL = "compact_conversation"
BUILTIN_TOOLS = (*FILESYSTEM_TOOLS, SUBAGENT_TOOL, TODO_TOOL, COMPACT_TOOL)
DEFAULT_TOOLS = FILESYSTEM_TOOLS

CONTEXT_SIZE_KINDS = ("tokens", "messages", "fraction")
RUBRIC_MAX_ITERATIONS = 5  # each grading pass is a paid call plus a revision turn (P12)

_Check = Callable[[Any], str | None]  # None when the value is fine, else what it must be


def _boolean(value: Any) -> str | None:
    return None if isinstance(value, bool) else "true or false"


def _positive_int(value: Any) -> str | None:
    ok = isinstance(value, int) and not isinstance(value, bool) and value > 0
    return None if ok else "a positive integer"


def _positive_int_or_false(value: Any) -> str | None:
    return None if value is False or _positive_int(value) is None else "a positive integer, or false to switch it off"


def _text(value: Any) -> str | None:
    return None if isinstance(value, str) and value.strip() else "a non-empty string"


def _names(value: Any) -> str | None:
    ok = isinstance(value, list) and all(isinstance(item, str) and item.strip() == item and item for item in value)
    if not ok:
        return "a list of distinct names"
    repeated = sorted({item for item in value if value.count(item) > 1})
    return f"a list of distinct names ('{repeated[0]}' is listed more than once)" if repeated else None


def context_size_problem(value: Any) -> str | None:
    """None for a valid `[kind, value]` pair."""
    if not isinstance(value, list) or len(value) != 2 or value[0] not in CONTEXT_SIZE_KINDS:
        return f"a [kind, value] pair with kind one of {', '.join(CONTEXT_SIZE_KINDS)}"
    kind, size = value
    if kind == "fraction":
        ok = isinstance(size, int | float) and not isinstance(size, bool) and 0 < size <= 1
        return None if ok else "a fraction in (0, 1]"
    return None if _positive_int(size) is None else f"a positive integer number of {kind}"


def _context_size(value: Any) -> str | None:
    return context_size_problem(value)


def _trigger(value: Any) -> str | None:
    # One [kind, value] pair, or a list of them: summarize when any one is reached.
    if isinstance(value, list) and value and all(isinstance(item, list) for item in value):
        problems = [context_size_problem(item) for item in value]
        return next((problem for problem in problems if problem), None)
    return context_size_problem(value)


def _context_size_or_false(value: Any) -> str | None:
    return None if value is False else context_size_problem(value)


def _iterations(value: Any) -> str | None:
    ok = _positive_int(value) is None and value <= RUBRIC_MAX_ITERATIONS
    return None if ok else f"an integer from 1 to {RUBRIC_MAX_ITERATIONS}"


TOP_LEVEL: Mapping[str, _Check] = {
    "tools": _names,
    "general_purpose_subagent": _boolean,
    "general_purpose_description": _text,
    "general_purpose_middleware": _names,
}
TABLES: Mapping[str, Mapping[str, _Check]] = {
    "main": {"middleware": _names},
    "filesystem": {
        "tool_token_limit_before_evict": _positive_int_or_false,
        "human_message_token_limit_before_evict": _positive_int_or_false,
        "grep_max_count": _positive_int,
        "max_output_bytes": _positive_int,
    },
    "summarization": {
        "enabled": _boolean,
        "trigger": _trigger,
        "keep": _context_size,
        "trim_tokens_to_summarize": _positive_int_or_false,
        "compact_tool": _boolean,
        "truncate_args": lambda value: None if isinstance(value, dict) else "a table",
    },
    "planning": {"todo_list": _boolean},
    "skills": {"pinned": _names, "gated_tools": _names},
    "rubric": {"max_iterations": _iterations},
}
TRUNCATE_ARGS: Mapping[str, _Check] = {
    "trigger": _context_size_or_false,
    "keep": _context_size,
    "max_length": _positive_int,
    "truncation_text": _text,
}

# deepagents' stock values, where it doesn't derive them from the model.
FILESYSTEM_DEFAULTS = {"tool_token_limit_before_evict": 20000, "human_message_token_limit_before_evict": 50000,
                       "grep_max_count": 1000, "max_output_bytes": 100000}  # fmt: skip
RUBRIC_DEFAULT_ITERATIONS = 3


def valve_problems(valves: Mapping[str, Any]) -> list[str]:
    """Unknown keys, wrong types and out-of-range values, table by table."""
    problems: list[str] = []
    for name, value in valves.items():
        if name in TOP_LEVEL:
            problems += _check(f"valve '{name}'", TOP_LEVEL[name], value)
        elif name in TABLES:
            if not isinstance(value, dict):
                problems.append(f"[valves.{name}] must be a table")
                continue
            problems += _table_problems(f"valves.{name}", TABLES[name], value)
            if name == "summarization" and isinstance(value.get("truncate_args"), dict):
                problems += _table_problems("valves.summarization.truncate_args", TRUNCATE_ARGS, value["truncate_args"])
        else:
            allowed = ", ".join([*TOP_LEVEL, *(f"[valves.{table}]" for table in TABLES)])
            problems.append(f"unknown valve '{name}' (allowed: {allowed})")
    if problems:
        return problems

    tools = set(valves.get("tools", DEFAULT_TOOLS))
    general_purpose = valves.get("general_purpose_subagent", False)
    for key in ("general_purpose_description", "general_purpose_middleware"):
        if key in valves and not general_purpose:
            problems.append(f"valve '{key}' configures the general-purpose subagent; set general_purpose_subagent = true")
    summarization = valves.get("summarization", {})
    pairs = (
        (summarization.get("compact_tool", False), COMPACT_TOOL, "[valves.summarization] compact_tool = true"),
        (valves.get("planning", {}).get("todo_list", False), TODO_TOOL, "[valves.planning] todo_list = true"),
    )
    for enabled, tool, valve in pairs:
        if enabled and tool not in tools:
            problems.append(f"{valve} adds the '{tool}' tool; list it in the 'tools' valve too")
        if tool in tools and not enabled:
            problems.append(f"valve 'tools' lists '{tool}', which exists only with {valve}")
    if summarization.get("compact_tool") and summarization.get("enabled") is False:
        problems.append("[valves.summarization] compact_tool needs the summarization it compacts with: enabled = true")
    for tool in valves.get("skills", {}).get("gated_tools", ()):
        if tool in BUILTIN_TOOLS or tool not in tools:
            problems.append(f"[valves.skills] gated_tools lists '{tool}': it must be an extension tool listed in 'tools'")
    return problems


def _table_problems(where: str, schema: Mapping[str, _Check], table: Mapping[str, Any]) -> list[str]:
    problems = []
    for key, value in table.items():
        if key not in schema:
            problems.append(f"[{where}] has unknown key '{key}' (allowed: {', '.join(schema)})")
        else:
            problems += _check(f"[{where}] {key}", schema[key], value)
    return problems


def _check(where: str, check: _Check, value: Any) -> list[str]:
    expected = check(value)
    return [] if expected is None else [f"{where} must be {expected}; got {value!r}"]


def resolve_valves(valves: Mapping[str, Any], extension_names: list[str]) -> dict[str, Any]:
    """Valid tables plus stock defaults, as the runner's JSON. False switch-offs become None."""

    def off(value: Any) -> Any:
        return None if value is False else value

    filesystem = {**FILESYSTEM_DEFAULTS, **valves.get("filesystem", {})}
    summarization = valves.get("summarization", {})
    truncate = summarization.get("truncate_args")
    main_middleware = list(valves.get("main", {}).get("middleware", extension_names))
    general_purpose = valves.get("general_purpose_subagent", False)
    return {
        "tools": list(valves.get("tools", DEFAULT_TOOLS)),
        "main_middleware": main_middleware,
        "general_purpose": {
            "enabled": general_purpose,
            "description": valves.get("general_purpose_description"),
            # By default the general-purpose subagent runs the main agent's extensions, each its own instance.
            "middleware": list(valves.get("general_purpose_middleware", main_middleware)) if general_purpose else [],
        },
        "filesystem": {key: off(value) for key, value in filesystem.items()},
        "summarization": {
            "enabled": summarization.get("enabled", True),
            "trigger": summarization.get("trigger"),
            "keep": summarization.get("keep"),
            "trim_tokens_to_summarize": off(summarization.get("trim_tokens_to_summarize", False)),
            "compact_tool": summarization.get("compact_tool", False),
            "truncate_args": None if truncate is None else {key: off(value) for key, value in truncate.items()},
        },
        "planning": {"todo_list": valves.get("planning", {}).get("todo_list", False)},
        "skills": {key: list(valves.get("skills", {}).get(key, [])) for key in ("pinned", "gated_tools")},
        "rubric_max_iterations": valves.get("rubric", {}).get("max_iterations", RUBRIC_DEFAULT_ITERATIONS),
    }
