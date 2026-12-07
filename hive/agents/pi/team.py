"""A Pi candidate's team: `team.toml` (structure) plus `agents/<role>.md` (words).

Spec: tasks/pi-team-topologies.md §1-2 and docs/FOUNDING_PRINCIPLES.md §5.5. A candidate
without `team.toml` is one agent, exactly as before. With it, the entry agent is always
`main` (D3): today's single agent, configured by SYSTEM.md, APPEND_SYSTEM.md and
[valves].tools. Each role is a helper that `main` (or another role) reaches over an edge:

- a `delegate` edge starts a fresh child per call, whose final text is the tool result;
- a `message` edge joins two standing peers that talk through mailboxes, both ways.

The shape (`single`, `manager-worker`, `hierarchical`, `peer`, `self-decomposing`, `mixed`)
is derived from the edges, never declared (D4), so it can't go stale when edges change.

This module parses and validates the pair (rules 1-9 of §2) and derives the shape. Rules
that need the rest of the candidate live in the adapter: the team tools may not appear in
[valves].tools, candidate extensions may not build agents (rule 11), and prompts that name
a role file must ship it (rule 12). Rule 10 needs the experiment's timeout and runs at build.

It also compiles a valid team into a TeamPlan (compile_team, §3 Build). Python compiles and
TypeScript executes: the plan holds every helper's exact argv tail, so the runtime
(team/hive-team.ts, HIVE's own and mounted read-only) only prefixes the binary it runs under
and appends the session dir and the task. The plan travels to the runtime in the HIVE_TEAM
environment variable, which the running agent can't rewrite for itself (D5).
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

TEAM_FILE = "team.toml"
AGENTS_DIR = "agents"
ROLE_PROMPT_SUFFIX = ".md"
TEAM_SCHEMA = 1

ENTRY_AGENT = "main"
# send_message's broadcast address.
BROADCAST_ADDRESS = "all"
# The tools HIVE's team runtime registers. HIVE adds them to an agent's --tools from its edges,
# so no candidate list may name them (a stale list could otherwise silently disable them).
DELEGATE_TOOL = "delegate"
MESSAGE_TOOLS = ("send_message", "read_messages")
TEAM_TOOLS = (DELEGATE_TOOL, *MESSAGE_TOOLS)
# Pi 0.75.3's built-in tools (dist/core/tools). Helpers get only these in v1 (D9).
PI_BUILTIN_TOOLS = ("read", "bash", "edit", "write", "grep", "find", "ls")

DELEGATE = "delegate"
MESSAGE = "message"
EDGE_MODES = (DELEGATE, MESSAGE)

# A role's name is its agent label prefix, its prompt file name and an enum value in `delegate`.
ROLE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
RESERVED_ROLE_NAMES: Mapping[str, str] = {
    ENTRY_AGENT: "the entry agent",
    BROADCAST_ADDRESS: "send_message's broadcast address",
    **{tool: "a team tool" for tool in TEAM_TOOLS},
    **{tool: "a Pi built-in tool" for tool in PI_BUILTIN_TOOLS},
}
DESCRIPTION_MAX_CHARS = 1000

TOP_LEVEL_KEYS = ("schema", "roles", "edges", "limits")
ROLE_KEYS = ("description", "tools")
EDGE_KEYS = ("from", "to", "mode")

SHAPES = ("single", "manager-worker", "hierarchical", "peer", "self-decomposing", "mixed")

# HIVE's team runtime: the only code that starts helpers. Mounted read-only as a single file in a
# container (D5); never part of a candidate, so candidates can't edit it.
TEAM_RUNTIME = Path(__file__).resolve().parent / "team" / "hive-team.ts"
# What the runtime reads from its environment (§3 Build). HIVE_AGENT, the agent's own label, is
# the adapter's (it labels gateway calls for single agents too).
ENV_TEAM_PLAN = "HIVE_TEAM"
ENV_TEAM_DEPTH = "HIVE_TEAM_DEPTH"
ENV_TEAM_DEADLINE_MS = "HIVE_TEAM_DEADLINE_MS"
# Seconds of the trial kept back from every helper: children are stopped this long before the
# trial's own timeout, so main can still answer after they die. Rule 10 needs a child's own
# timeout to fit below it too.
TEAM_DEADLINE_RESERVE_S = 20
PLAN_SCHEMA = 1


@dataclass(frozen=True)
class LimitRule:
    default: int
    low: int
    high: int
    why: str


# Every limit, its default (the spec's example), its inclusive range and the reason for it.
LIMIT_RULES: Mapping[str, LimitRule] = {
    "max_depth": LimitRule(1, 1, 3, "the longest delegate chain below main"),
    "max_fanout": LimitRule(3, 1, 8, "tasks in one delegate call"),
    # The gateway allows 8 calls in flight and main keeps one.
    "max_concurrent": LimitRule(3, 1, 7, "helpers running at once in the whole trial"),
    "max_agents_total": LimitRule(8, 1, 16, "helpers started per trial"),
    "max_turns_per_child": LimitRule(30, 1, 200, "turns before a child is stopped"),
    # The upper bound against the trial's own timeout is checked at build (rule 10).
    "child_timeout_s": LimitRule(240, 1, 86_400, "seconds a child may run"),
    "max_result_chars": LimitRule(20_000, 1, 1_000_000, "characters of a child's answer returned to its caller"),
    "read_wait_max_s": LimitRule(120, 1, 300, "the ceiling on read_messages' wait_s"),
}


@dataclass(frozen=True)
class Role:
    name: str
    description: str
    tools: tuple[str, ...]  # built-ins only; HIVE adds the team tools its edges imply
    prompt: Path  # agents/<name>.md, absolute: appended to Pi's stock prompt (D10)


@dataclass(frozen=True)
class Edge:
    source: str  # `from` in team.toml
    target: str  # `to`
    mode: str  # "delegate" or "message"


@dataclass(frozen=True)
class TeamLimits:
    max_depth: int = LIMIT_RULES["max_depth"].default
    max_fanout: int = LIMIT_RULES["max_fanout"].default
    max_concurrent: int = LIMIT_RULES["max_concurrent"].default
    max_agents_total: int = LIMIT_RULES["max_agents_total"].default
    max_turns_per_child: int = LIMIT_RULES["max_turns_per_child"].default
    child_timeout_s: int = LIMIT_RULES["child_timeout_s"].default
    max_result_chars: int = LIMIT_RULES["max_result_chars"].default
    read_wait_max_s: int = LIMIT_RULES["read_wait_max_s"].default


@dataclass(frozen=True)
class Team:
    roles: tuple[Role, ...]  # sorted by name
    edges: tuple[Edge, ...]  # in file order
    limits: TeamLimits
    shape: str


def read_team(root: Path, role_files: Sequence[PurePosixPath]) -> tuple[Team | None, list[str]]:
    """The candidate's team and every problem with it (rules 1-9).

    `role_files` are the candidate's content files under agents/, relative to `root`, so the
    files checked are the files hashed. The team is None when the candidate has none, or when
    team.toml can't be read at all; otherwise it is returned even with problems, for reporting.
    """
    team_path = root / TEAM_FILE
    has_agents = bool(role_files) or (root / AGENTS_DIR).is_dir()
    if not team_path.is_file():
        if has_agents:
            return None, [f"'{AGENTS_DIR}/' needs a {TEAM_FILE} that declares its roles; add one or delete '{AGENTS_DIR}/'"]
        return None, []

    try:
        data = tomllib.loads(team_path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        return None, [f"'{TEAM_FILE}' is not valid TOML: {error}"]

    problems: list[str] = []
    if not has_agents:
        problems.append(f"'{TEAM_FILE}' needs an '{AGENTS_DIR}/' directory with one <role>.md per role")
    problems.extend(_unknown_keys(f"'{TEAM_FILE}'", data, TOP_LEVEL_KEYS))
    schema = data.get("schema")
    if isinstance(schema, bool) or schema != TEAM_SCHEMA:
        problems.append(f"'{TEAM_FILE}': 'schema' must be {TEAM_SCHEMA}; got {schema!r}")

    prompts, prompt_problems = _role_prompts(root, role_files)
    problems.extend(prompt_problems)
    roles, role_problems = _roles(root, data.get("roles", {}), prompts)
    problems.extend(role_problems)
    edges, edge_problems = _edges(data.get("edges", []), {role.name for role in roles})
    problems.extend(edge_problems)
    limits, limit_problems = _limits(data.get("limits", {}))
    problems.extend(limit_problems)
    problems.extend(_graph_problems(roles, edges, limits))

    return Team(roles=roles, edges=edges, limits=limits, shape=derive_shape(edges)), problems


def _unknown_keys(where: str, table: Mapping[str, Any], allowed: Sequence[str]) -> list[str]:
    return [f"{where}: unknown key '{key}' (allowed: {', '.join(allowed)})" for key in table if key not in allowed]


def _role_prompts(root: Path, role_files: Sequence[PurePosixPath]) -> tuple[dict[str, Path], list[str]]:
    """agents/<name>.md files by name (rule 3: only .md files, directly in agents/)."""
    prompts: dict[str, Path] = {}
    problems = []
    for relative in role_files:
        shown = relative.as_posix()
        if len(relative.parts) != 2 or relative.suffix != ROLE_PROMPT_SUFFIX:
            problems.append(f"'{shown}': '{AGENTS_DIR}/' may only hold role prompts, <role>.md, directly inside it")
        else:
            prompts[relative.stem] = root / relative
    return prompts, problems


def _roles(root: Path, table: Any, prompts: Mapping[str, Path]) -> tuple[tuple[Role, ...], list[str]]:
    if not isinstance(table, dict):
        return (), [f"'{TEAM_FILE}': 'roles' must be a table of [roles.<name>] tables"]
    problems = []
    roles = []
    for name in sorted(table):
        where = f"'{TEAM_FILE}' [roles.{name}]"
        settings = table[name]
        if not ROLE_NAME.match(name):
            problems.append(f"{where}: role names are 1-32 lowercase letters, digits and underscores, starting with "
                            f"a letter; got '{name}'")  # fmt: skip
        elif name in RESERVED_ROLE_NAMES:
            problems.append(f"{where}: the name '{name}' is reserved for {RESERVED_ROLE_NAMES[name]}")
        if not isinstance(settings, dict):
            problems.append(f"{where}: must be a table with 'description' and 'tools'")
            continue
        problems.extend(_unknown_keys(where, settings, ROLE_KEYS))

        description = settings.get("description")
        if not isinstance(description, str) or not description.strip():
            problems.append(f"{where}: 'description' must be a non-empty string")
        elif len(description) > DESCRIPTION_MAX_CHARS:
            problems.append(f"{where}: 'description' is {len(description)} characters; the limit is "
                            f"{DESCRIPTION_MAX_CHARS}")  # fmt: skip

        tools = settings.get("tools")
        if not isinstance(tools, list) or not all(isinstance(tool, str) for tool in tools):
            problems.append(f"{where}: 'tools' must be a list of Pi built-in tool names "
                            f"({', '.join(PI_BUILTIN_TOOLS)})")  # fmt: skip
            tools = []
        for tool in tools:
            if tool in TEAM_TOOLS:
                problems.append(f"{where}: '{tool}' is a team tool; HIVE adds team tools from the role's edges, so "
                                "leave it out of 'tools'")  # fmt: skip
            elif tool not in PI_BUILTIN_TOOLS:
                problems.append(f"{where}: '{tool}' is not a Pi built-in tool; helpers get built-ins only "
                                f"({', '.join(PI_BUILTIN_TOOLS)})")  # fmt: skip
        if len(set(tools)) != len(tools):
            problems.append(f"{where}: 'tools' lists a tool more than once")

        prompt = prompts.get(name)
        if prompt is None:
            problems.append(f"{where}: role '{name}' has no prompt file '{AGENTS_DIR}/{name}{ROLE_PROMPT_SUFFIX}'")
        elif not prompt.read_text(encoding="utf-8", errors="replace").strip():
            problems.append(f"'{AGENTS_DIR}/{name}{ROLE_PROMPT_SUFFIX}' is empty; a role's prompt is its whole "
                            "instructions")  # fmt: skip
        roles.append(Role(name=name, description=description if isinstance(description, str) else "",
                          tools=tuple(tools), prompt=prompt or root / AGENTS_DIR / f"{name}{ROLE_PROMPT_SUFFIX}"))  # fmt: skip

    for name in sorted(set(prompts) - set(table)):
        problems.append(f"'{AGENTS_DIR}/{name}{ROLE_PROMPT_SUFFIX}' has no role in {TEAM_FILE}; add "
                        f"[roles.{name}] or delete the file")  # fmt: skip
    return tuple(roles), problems


def _edges(entries: Any, role_names: set[str]) -> tuple[tuple[Edge, ...], list[str]]:
    if not isinstance(entries, list):
        return (), [f"'{TEAM_FILE}': 'edges' must be an array of [[edges]] tables"]
    problems = []
    edges: list[Edge] = []
    seen: set[tuple[str, ...]] = set()
    endpoints = {ENTRY_AGENT, *role_names}
    for index, entry in enumerate(entries, start=1):
        where = f"'{TEAM_FILE}' edge {index}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: must be a table with 'from', 'to' and 'mode'")
            continue
        problems.extend(_unknown_keys(where, entry, EDGE_KEYS))
        source, target, mode = entry.get("from"), entry.get("to"), entry.get("mode")
        broken = False
        for key, value in (("from", source), ("to", target)):
            if not isinstance(value, str):
                problems.append(f"{where}: '{key}' must be 'main' or a role name; got {value!r}")
                broken = True
            elif value not in endpoints:
                problems.append(f"{where}: '{key}' names '{value}', which is neither 'main' nor a role in [roles]")
                broken = True
        if mode not in EDGE_MODES:
            problems.append(f"{where}: 'mode' must be one of {', '.join(EDGE_MODES)}; got {mode!r}")
            broken = True
        if broken:
            continue
        if mode == DELEGATE and target == ENTRY_AGENT:
            problems.append(f"{where}: no delegate edge may lead into 'main'; main is the entry, never a child")
            continue
        if mode == MESSAGE and source == target:
            problems.append(f"{where}: a message edge joins two different agents; '{source}' can't message itself")
            continue
        # Message edges are two-way, so a->b and b->a are the same edge.
        key = (mode, *sorted((source, target))) if mode == MESSAGE else (mode, source, target)
        if key in seen:
            problems.append(f"{where}: duplicate {mode} edge between '{source}' and '{target}'")
            continue
        seen.add(key)
        edges.append(Edge(source=source, target=target, mode=mode))
    return tuple(edges), problems


def _limits(table: Any) -> tuple[TeamLimits, list[str]]:
    if not isinstance(table, dict):
        return TeamLimits(), [f"'{TEAM_FILE}': 'limits' must be a table"]
    problems = _unknown_keys(f"'{TEAM_FILE}' [limits]", table, tuple(LIMIT_RULES))
    values: dict[str, int] = {}
    for key, rule in LIMIT_RULES.items():
        if key not in table:
            continue
        value = table[key]
        if isinstance(value, bool) or not isinstance(value, int) or not rule.low <= value <= rule.high:
            problems.append(f"'{TEAM_FILE}' [limits]: '{key}' ({rule.why}) must be a whole number from {rule.low} to "
                            f"{rule.high}; got {value!r}")  # fmt: skip
        else:
            values[key] = value
    return TeamLimits(**values), problems


def peers_of(edges: Sequence[Edge]) -> set[str]:
    """Roles joined by a message edge: standing agents started at main's start (D7)."""
    return {name for edge in edges if edge.mode == MESSAGE for name in (edge.source, edge.target)} - {ENTRY_AGENT}


def _graph_problems(roles: Sequence[Role], edges: Sequence[Edge], limits: TeamLimits) -> list[str]:
    """Rules 6-9 over the edges that parsed."""
    problems = []
    names = {role.name for role in roles}
    neighbours: dict[str, set[str]] = {}
    for edge in edges:
        neighbours.setdefault(edge.source, set()).add(edge.target)
        if edge.mode == MESSAGE:
            neighbours.setdefault(edge.target, set()).add(edge.source)

    # Rule 6. Message edges are two-way, so a peer written as `from` still reaches main.
    if not neighbours.get(ENTRY_AGENT):
        problems.append(f"'{TEAM_FILE}': 'main' has no edge, so no role can ever run; add an edge from main")
    reached = {ENTRY_AGENT}
    frontier = [ENTRY_AGENT]
    while frontier:
        for name in neighbours.get(frontier.pop(), ()):
            if name not in reached:
                reached.add(name)
                frontier.append(name)
    for name in sorted(names - reached):
        problems.append(f"'{TEAM_FILE}': role '{name}' is not reachable from main by any edge, so it can never run")

    # Rule 7. A self-edge (self-decomposing) is the one allowed delegate cycle.
    children = _delegate_children(edges)
    cycle = _find_cycle(children)
    if cycle:
        problems.append(f"'{TEAM_FILE}': delegate edges form a cycle ({' -> '.join(cycle)}); only a role delegating "
                        "to itself may loop, and max_depth bounds it")  # fmt: skip

    # Rule 8.
    delegate_targets = {edge.target for edge in edges if edge.mode == DELEGATE}
    peers = peers_of(edges)
    for name in sorted(delegate_targets & peers):
        problems.append(f"'{TEAM_FILE}': role '{name}' is both a delegate target and a message peer; a peer is a "
                        "standing agent and a delegate target is started per call, so pick one")  # fmt: skip

    # Rule 9, beyond the ranges: peers are long-lived and each holds a slot for the whole trial.
    if len(peers) > limits.max_concurrent:
        problems.append(f"'{TEAM_FILE}' [limits]: 'max_concurrent' is {limits.max_concurrent} but there are "
                        f"{len(peers)} peers, which all run for the whole trial")  # fmt: skip
    if len(peers) > limits.max_agents_total:
        problems.append(f"'{TEAM_FILE}' [limits]: 'max_agents_total' is {limits.max_agents_total} but there are "
                        f"{len(peers)} peers, which are all started")  # fmt: skip
    # A role below max_depth could never be started: the runtime withholds `delegate` there.
    if not cycle:
        for name, depth in sorted(_delegate_depths(children).items()):
            if depth > limits.max_depth:
                problems.append(f"'{TEAM_FILE}' [limits]: role '{name}' sits {depth} delegate levels below main but "
                                f"'max_depth' is {limits.max_depth}, so it could never be started")  # fmt: skip
    return problems


def _delegate_children(edges: Sequence[Edge]) -> dict[str, list[str]]:
    """Delegate edges by caller, self-edges left out."""
    children: dict[str, list[str]] = {}
    for edge in edges:
        if edge.mode == DELEGATE and edge.source != edge.target:
            children.setdefault(edge.source, []).append(edge.target)
    return children


def _find_cycle(children: Mapping[str, Sequence[str]]) -> list[str]:
    """One cycle in the delegate graph as a closed path, or [] when it is acyclic."""
    state: dict[str, int] = {}  # 1 = on the current path, 2 = done
    path: list[str] = []

    def visit(name: str) -> list[str]:
        state[name] = 1
        path.append(name)
        for child in children.get(name, ()):
            if state.get(child) == 1:
                return [*path[path.index(child) :], child]
            if child not in state:
                found = visit(child)
                if found:
                    return found
        path.pop()
        state[name] = 2
        return []

    for name in sorted(children):
        if name not in state:
            found = visit(name)
            if found:
                return found
    return []


def _delegate_depths(children: Mapping[str, Sequence[str]]) -> dict[str, int]:
    """Each role's longest delegate chain from main (main is 0), self-edges left out. Acyclic only."""
    order: list[str] = []  # reverse postorder from main: every caller before its children
    seen: set[str] = set()

    def visit(name: str) -> None:
        seen.add(name)
        for child in children.get(name, ()):
            if child not in seen:
                visit(child)
        order.append(name)

    visit(ENTRY_AGENT)
    depths = {ENTRY_AGENT: 0}
    for name in reversed(order):
        for child in children.get(name, ()):
            depths[child] = max(depths.get(child, 0), depths[name] + 1)
    del depths[ENTRY_AGENT]
    return depths


def derive_shape(edges: Sequence[Edge]) -> str:
    """The team's shape from its edges alone (D4); see SHAPES and the module doc."""
    if not edges:
        return "single"
    modes = {edge.mode for edge in edges}
    if modes == {MESSAGE}:
        return "peer"
    if modes != {DELEGATE}:
        return "mixed"
    self_edges = [edge for edge in edges if edge.source == edge.target]
    if self_edges:
        # One role that main delegates to and that may split its work among copies of itself.
        role = self_edges[0].target
        if set(edges) == {Edge(ENTRY_AGENT, role, DELEGATE), Edge(role, role, DELEGATE)}:
            return "self-decomposing"
        return "mixed"
    children = _delegate_children(edges)
    if _find_cycle(children):
        return "mixed"
    depth = max(_delegate_depths(children).values(), default=0)
    if depth == 1 and all(edge.source == ENTRY_AGENT for edge in edges):
        return "manager-worker"
    if depth >= 2:
        return "hierarchical"
    return "mixed"


# --- compiling a team into the plan the runtime executes (§3 Build) ------------------------


@dataclass(frozen=True)
class AgentPlan:
    """One agent of the trial as the runtime starts it. Main's argv is the adapter's own, so
    main's plan carries only its tools and edges."""

    name: str  # "main" or a role name
    tools: tuple[str, ...]  # its whole --tools list: built-ins (or main's valve) plus team tools
    delegates: tuple[str, ...]  # roles it may `delegate` to, sorted (the tool's enum)
    peers: tuple[str, ...]  # agents it may message, sorted (message edges are two-way)
    description: str = ""
    argv: tuple[str, ...] = ()  # a helper's argv tail: everything but the binary, session dir and task
    # The form started at max_depth: no `delegate`, and no runtime unless message tools remain.
    leaf_argv: tuple[str, ...] = ()


@dataclass(frozen=True)
class TeamPlan:
    shape: str
    limits: TeamLimits
    runtime: Path  # TEAM_RUNTIME, resolved: the path a container sees it at too
    main: AgentPlan
    roles: tuple[AgentPlan, ...]  # sorted by name

    def role(self, name: str) -> AgentPlan:
        for plan in self.roles:
            if plan.name == name:
                return plan
        raise KeyError(name)

    def to_json(self) -> str:
        """The plan as the runtime reads it from HIVE_TEAM: compact, keys sorted, so stable."""
        agents: dict[str, dict[str, Any]] = {
            self.main.name: {"tools": list(self.main.tools), "delegates": list(self.main.delegates),
                             "peers": list(self.main.peers)},
        }  # fmt: skip
        for plan in self.roles:
            agents[plan.name] = {
                "tools": list(plan.tools),
                "delegates": list(plan.delegates),
                "peers": list(plan.peers),
                "description": plan.description,
                "argv": list(plan.argv),
                "leaf_argv": list(plan.leaf_argv),
            }
        limits = {key: getattr(self.limits, key) for key in LIMIT_RULES}
        plan = {"schema": PLAN_SCHEMA, "shape": self.shape, "runtime": str(self.runtime), "limits": limits,
                "agents": agents}  # fmt: skip
        return json.dumps(plan, sort_keys=True, separators=(",", ":"))


def team_tools_of(name: str, edges: Sequence[Edge]) -> tuple[str, ...]:
    """The team tools an agent's edges give it, in TEAM_TOOLS order (the coupling rule, §1)."""
    tools: list[str] = []
    if delegates_of(name, edges):
        tools.append(DELEGATE_TOOL)
    if message_partners_of(name, edges):
        tools.extend(MESSAGE_TOOLS)
    return tuple(tools)


def delegates_of(name: str, edges: Sequence[Edge]) -> tuple[str, ...]:
    return tuple(sorted({edge.target for edge in edges if edge.mode == DELEGATE and edge.source == name}))


def message_partners_of(name: str, edges: Sequence[Edge]) -> tuple[str, ...]:
    partners = set()
    for edge in edges:
        if edge.mode == MESSAGE and name in (edge.source, edge.target):
            partners.add(edge.target if edge.source == name else edge.source)
    return tuple(sorted(partners))


def compile_team(team: Team, *, head: Sequence[str], thinking: str, main_tools: Sequence[str],
                 trial_timeout_s: float) -> TeamPlan:  # fmt: skip
    """The plan for a valid team (§3 Build).

    `head` is the leading flags every Pi of the trial shares, exactly as main's argv starts
    (mode, print, isolation, offline); main's `--model` comes after it and a helper never gets
    one, since it inherits the locked defaultModel from the shared settings.json. A helper's
    tail is then `--thinking`, its tools, an empty system prompt (the stock one, D10) with its
    role file appended the way main's APPEND_SYSTEM.md is, and the runtime only if it has team
    tools. Never `--no-session` and never a session dir: the runtime adds the dir per child.

    Raises ValueError for rule 10 (the child timeout must fit inside the trial's)."""
    limit = trial_timeout_s - TEAM_DEADLINE_RESERVE_S
    if not team.limits.child_timeout_s < limit:
        raise ValueError(f"'{TEAM_FILE}' [limits]: 'child_timeout_s' is {team.limits.child_timeout_s} but must be below "
                         f"the trial's timeout_s ({trial_timeout_s:g}) minus {TEAM_DEADLINE_RESERVE_S} s kept for "
                         f"main to answer, i.e. below {limit:g}")  # fmt: skip
    runtime = TEAM_RUNTIME.resolve()

    def tail(tools: Sequence[str], prompt: Path, with_runtime: bool) -> tuple[str, ...]:
        return (
            *head,
            "--thinking", thinking,
            *(["--tools", ",".join(tools)] if tools else ["--no-tools"]),
            "--system-prompt", "",
            "--append-system-prompt", str(prompt),
            *(["-e", str(runtime)] if with_runtime else []),
        )  # fmt: skip

    roles = []
    for role in team.roles:
        team_tools = team_tools_of(role.name, team.edges)
        leaf_team_tools = tuple(tool for tool in team_tools if tool != DELEGATE_TOOL)
        roles.append(AgentPlan(
            name=role.name,
            tools=(*role.tools, *team_tools),
            delegates=delegates_of(role.name, team.edges),
            peers=message_partners_of(role.name, team.edges),
            description=role.description,
            argv=tail((*role.tools, *team_tools), role.prompt, bool(team_tools)),
            leaf_argv=tail((*role.tools, *leaf_team_tools), role.prompt, bool(leaf_team_tools)),
        ))  # fmt: skip
    main = AgentPlan(
        name=ENTRY_AGENT,
        tools=(*main_tools, *team_tools_of(ENTRY_AGENT, team.edges)),
        delegates=delegates_of(ENTRY_AGENT, team.edges),
        peers=message_partners_of(ENTRY_AGENT, team.edges),
    )
    return TeamPlan(shape=team.shape, limits=team.limits, runtime=runtime, main=main, roles=tuple(roles))


def team_environment(plan: TeamPlan, deadline_ms: int) -> dict[str, str]:
    """What main's process gets besides its label (§3 Build): the plan, its depth (0) and the
    wall-clock deadline (epoch ms) every helper must finish by."""
    return {ENV_TEAM_PLAN: plan.to_json(), ENV_TEAM_DEPTH: "0", ENV_TEAM_DEADLINE_MS: str(deadline_ms)}
