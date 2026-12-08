"""A Pi candidate's team: `team.toml` plus `agents/<role>.md`, validated and shaped
(tasks/pi-team-topologies.md §1-2, D3, D4, D12).

Every test goes through `PiAdapter.validate` or `read_layout`, the way the loop sees a
candidate. Each validation rule of the spec has its own test.
"""

import json
import re
from pathlib import Path

import pytest

from hive.agents.pi import PiAdapter
from hive.agents.pi.adapter import ISOLATION_FLAGS, read_layout
from hive.agents.pi.team import TEAM_RUNTIME, Edge, derive_shape
from hive.candidate import Candidate
from hive.contracts import ModelSpec

MANAGER_WORKER = """\
schema = 1

[roles.worker]
description = "Implements one subtask."
tools = ["read", "bash", "edit", "write"]

[roles.checker]
description = "Runs the tests."
tools = ["read", "bash", "grep"]

[[edges]]
from = "main"
to = "worker"
mode = "delegate"

[[edges]]
from = "main"
to = "checker"
mode = "delegate"
"""

ROLE_FILES = {"agents/worker.md": "You implement one subtask.\n", "agents/checker.md": "You run the tests.\n"}


def write_candidate(root: Path, files: dict[str, str], valves: str = 'tools = ["read", "bash", "edit", "write"]\n') -> Candidate:
    root.mkdir(parents=True, exist_ok=True)
    (root / "candidate.toml").write_text(
        f'schema_version = 1\nagent = "pi"\ndescription = "test"\n\n[valves]\n{valves}'
    )
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return Candidate.load(root)


def team_toml(roles: dict[str, list[str]], edges: list[tuple[str, str, str]], limits: str = "") -> str:
    """A team.toml with one role per (name, tools) and one edge per (from, to, mode)."""
    lines = ["schema = 1", ""]
    for name, tools in roles.items():
        quoted = ", ".join(f'"{tool}"' for tool in tools)
        lines += [f"[roles.{name}]", f'description = "The {name}."', f"tools = [{quoted}]", ""]
    for source, target, mode in edges:
        lines += ["[[edges]]", f'from = "{source}"', f'to = "{target}"', f'mode = "{mode}"', ""]
    if limits:
        lines += ["[limits]", limits]
    return "\n".join(lines) + "\n"


def team_files(roles: dict[str, list[str]], edges: list[tuple[str, str, str]], limits: str = "") -> dict[str, str]:
    files = {"team.toml": team_toml(roles, edges, limits)}
    files.update({f"agents/{name}.md": f"You are the {name}.\n" for name in roles})
    return files


def problems_of(tmp_path: Path, files: dict[str, str], **kwargs) -> list[str]:
    return PiAdapter().validate(write_candidate(tmp_path / "cand", files, **kwargs))


def assert_one_problem_mentions(problems: list[str], *fragments: str) -> None:
    assert any(all(fragment in problem for fragment in fragments) for problem in problems), problems


# --- a valid team ---------------------------------------------------------------------------


def test_a_valid_manager_worker_team_has_no_problems(tmp_path):
    assert problems_of(tmp_path, {"team.toml": MANAGER_WORKER, **ROLE_FILES}) == []


def test_read_layout_returns_the_team_and_its_role_files(tmp_path):
    candidate = write_candidate(tmp_path / "cand", {"team.toml": MANAGER_WORKER, **ROLE_FILES})
    layout = read_layout(candidate.root)
    assert layout.problems == ()
    assert layout.team is not None
    assert [role.name for role in layout.team.roles] == ["checker", "worker"]
    worker = next(role for role in layout.team.roles if role.name == "worker")
    assert worker.tools == ("read", "bash", "edit", "write")
    assert worker.prompt == candidate.root / "agents" / "worker.md"
    assert layout.roles == (candidate.root / "agents" / "checker.md", candidate.root / "agents" / "worker.md")
    assert layout.team.limits.max_fanout == 3  # the default when [limits] leaves it out
    assert layout.team.shape == "manager-worker"


def test_a_candidate_without_a_team_has_none(tmp_path):
    candidate = write_candidate(tmp_path / "cand", {})
    layout = read_layout(candidate.root)
    assert layout.team is None
    assert layout.roles == ()


def test_the_pi_baseline_harness_still_validates():
    root = Path(__file__).resolve().parent.parent / "harnesses" / "pi-baseline"
    assert PiAdapter().validate(Candidate.load(root)) == []


# --- rule 1: the file pair, schema, unknown keys ----------------------------------------


def test_rejects_agents_dir_without_team_file(tmp_path):
    assert_one_problem_mentions(problems_of(tmp_path, ROLE_FILES), "agents/", "team.toml")


def test_rejects_team_file_without_agents_dir(tmp_path):
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": MANAGER_WORKER}), "team.toml", "agents/")


def test_rejects_a_schema_other_than_1(tmp_path):
    text = MANAGER_WORKER.replace("schema = 1", "schema = 2")
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "schema")


def test_rejects_a_team_file_that_is_not_toml(tmp_path):
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": "schema = [", **ROLE_FILES}), "team.toml", "TOML")


@pytest.mark.parametrize(
    "text, key",
    [
        (MANAGER_WORKER + "\nkind = \"manager-worker\"\n", "kind"),
        (MANAGER_WORKER.replace('tools = ["read", "bash", "grep"]', 'tools = ["read"]\nmodel = "gpt-5"'), "model"),
        (MANAGER_WORKER.replace('mode = "delegate"\n', 'mode = "delegate"\nweight = 2\n', 1), "weight"),
        (MANAGER_WORKER + "\n[limits]\nmax_children = 3\n", "max_children"),
    ],
    ids=["top-level", "role", "edge", "limits"],
)
def test_rejects_unknown_team_key(tmp_path, text, key):
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "unknown key", key)


# --- rule 2: role names ------------------------------------------------------------------


@pytest.mark.parametrize("name", ["main", "all", "delegate", "send_message", "read_messages", "bash", "grep", "ls"])
def test_rejects_reserved_role_names(tmp_path, name):
    files = team_files({name: ["read"]}, [("main", name, "delegate")])
    assert_one_problem_mentions(problems_of(tmp_path, files), f"'{name}'", "reserved")


@pytest.mark.parametrize("name", ["Worker", "2nd", "a-b", "w" * 33])
def test_rejects_badly_formed_role_names(tmp_path, name):
    files = team_files({"worker": ["read"]}, [("main", "worker", "delegate")])
    files["team.toml"] = files["team.toml"].replace("[roles.worker]", f'[roles."{name}"]').replace(
        'to = "worker"', f'to = "{name}"'
    )
    files[f"agents/{name}.md"] = files.pop("agents/worker.md")
    assert_one_problem_mentions(problems_of(tmp_path, files), f"'{name}'", "role names")


# --- rule 3: one prompt file per role, nothing else in agents/ -------------------------


def test_rejects_role_without_prompt_file(tmp_path):
    files = {"team.toml": MANAGER_WORKER, "agents/worker.md": "You implement one subtask.\n"}
    assert_one_problem_mentions(problems_of(tmp_path, files), "checker", "agents/checker.md")


def test_rejects_an_empty_role_prompt_file(tmp_path):
    files = {"team.toml": MANAGER_WORKER, **ROLE_FILES, "agents/checker.md": "  \n"}
    assert_one_problem_mentions(problems_of(tmp_path, files), "agents/checker.md", "empty")


def test_rejects_orphan_agents_md(tmp_path):
    files = {"team.toml": MANAGER_WORKER, **ROLE_FILES, "agents/reviewer.md": "You review.\n"}
    assert_one_problem_mentions(problems_of(tmp_path, files), "agents/reviewer.md", "no role")


@pytest.mark.parametrize("relative", ["agents/notes.txt", "agents/worker/extra.md"])
def test_rejects_anything_but_markdown_files_directly_in_agents(tmp_path, relative):
    files = {"team.toml": MANAGER_WORKER, **ROLE_FILES, relative: "x\n"}
    assert_one_problem_mentions(problems_of(tmp_path, files), relative)


def test_rejects_agents_as_a_file(tmp_path):
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": MANAGER_WORKER, "agents": "x"}), "'agents'")


# --- rule 4: description and role tools ---------------------------------------------------


@pytest.mark.parametrize("description", ['""', '"   "', '"' + "x" * 1001 + '"', "3"])
def test_rejects_a_missing_empty_or_long_description(tmp_path, description):
    text = MANAGER_WORKER.replace('description = "Runs the tests."', f"description = {description}")
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "checker", "description")


def test_rejects_a_role_without_a_description(tmp_path):
    text = MANAGER_WORKER.replace('description = "Runs the tests."\n', "")
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "checker", "description")


def test_rejects_role_tools_that_are_not_pi_built_ins(tmp_path):
    text = MANAGER_WORKER.replace('tools = ["read", "bash", "grep"]', 'tools = ["read", "web_search"]')
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "checker", "web_search")


def test_rejects_role_tools_that_are_not_a_list_of_names(tmp_path):
    text = MANAGER_WORKER.replace('tools = ["read", "bash", "grep"]', 'tools = "read"')
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "checker", "tools")


# --- rule 5: edges --------------------------------------------------------------------------


def test_rejects_an_edge_to_an_unknown_role(tmp_path):
    text = MANAGER_WORKER + '\n[[edges]]\nfrom = "main"\nto = "ghost"\nmode = "delegate"\n'
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "ghost")


def test_rejects_a_duplicate_edge(tmp_path):
    text = MANAGER_WORKER + '\n[[edges]]\nfrom = "main"\nto = "worker"\nmode = "delegate"\n'
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), "duplicate", "worker")


def test_a_message_edge_written_both_ways_is_a_duplicate(tmp_path):
    files = team_files({"critic": ["read"]}, [("main", "critic", "message"), ("critic", "main", "message")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "duplicate", "critic")


def test_rejects_an_unknown_edge_mode(tmp_path):
    files = team_files({"worker": ["read"]}, [("main", "worker", "broadcast")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "mode", "broadcast")


def test_rejects_delegate_edge_into_main(tmp_path):
    files = team_files({"worker": ["read"]}, [("main", "worker", "delegate"), ("worker", "main", "delegate")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "main", "delegate")


def test_rejects_a_message_edge_from_an_agent_to_itself(tmp_path):
    files = team_files({"critic": ["read"]}, [("main", "critic", "message"), ("critic", "critic", "message")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "critic", "itself")


# --- rule 6: reachability -----------------------------------------------------------------


def test_rejects_unreachable_role(tmp_path):
    files = team_files({"worker": ["read"], "spare": ["read"]}, [("main", "worker", "delegate")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "spare", "reachable")


def test_rejects_a_team_whose_main_has_no_edge(tmp_path):
    files = team_files({"lead": ["read"], "coder": ["read"]}, [("lead", "coder", "delegate")])
    assert_one_problem_mentions(problems_of(tmp_path, files), "main", "edge")


def test_a_message_edge_written_towards_main_reaches_the_peer(tmp_path):
    files = team_files({"critic": ["read"]}, [("critic", "main", "message")])
    assert problems_of(tmp_path, files) == []


# --- rule 7: cycles -------------------------------------------------------------------------


def test_rejects_cycle_other_than_self_edge(tmp_path):
    files = team_files(
        {"lead": ["read"], "coder": ["read"]},
        [("main", "lead", "delegate"), ("lead", "coder", "delegate"), ("coder", "lead", "delegate")],
        "max_depth = 3",
    )
    assert_one_problem_mentions(problems_of(tmp_path, files), "cycle")


def test_a_delegate_self_edge_is_allowed(tmp_path):
    files = team_files({"general": ["read", "bash"]}, [("main", "general", "delegate"), ("general", "general", "delegate")])
    assert problems_of(tmp_path, files) == []


# --- rule 8: delegate target or peer, never both ------------------------------------------


def test_rejects_role_both_delegate_target_and_peer(tmp_path):
    files = team_files(
        {"critic": ["read"], "worker": ["read"]},
        [("main", "worker", "delegate"), ("main", "critic", "message"), ("critic", "worker", "message")],
    )
    assert_one_problem_mentions(problems_of(tmp_path, files), "worker", "peer", "delegate")


# --- rule 9: limits -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "limit",
    [
        "max_depth = 0",
        "max_depth = 4",
        "max_fanout = 9",
        "max_concurrent = 8",
        "max_agents_total = 17",
        "max_turns_per_child = 0",
        "max_turns_per_child = 201",
        "child_timeout_s = 0",
        "max_result_chars = 0",
        "read_wait_max_s = 301",
        "max_fanout = true",
        "max_fanout = 2.5",
    ],
)
def test_rejects_limits_out_of_range(tmp_path, limit):
    text = MANAGER_WORKER + f"\n[limits]\n{limit}\n"
    key = limit.split(" = ")[0]
    assert_one_problem_mentions(problems_of(tmp_path, {"team.toml": text, **ROLE_FILES}), key)


def test_rejects_fewer_concurrent_slots_or_agents_than_peers(tmp_path):
    peers = {"critic": ["read"], "tester": ["read"]}
    edges = [("main", "critic", "message"), ("main", "tester", "message"), ("critic", "tester", "message")]
    concurrent = problems_of(tmp_path / "a", team_files(peers, edges, "max_concurrent = 1"))
    total = problems_of(tmp_path / "b", team_files(peers, edges, "max_agents_total = 1"))
    assert_one_problem_mentions(concurrent, "max_concurrent", "peers")
    assert_one_problem_mentions(total, "max_agents_total", "peers")


def test_rejects_a_team_deeper_than_its_max_depth(tmp_path):
    files = team_files(
        {"lead": ["read"], "coder": ["read"]},
        [("main", "lead", "delegate"), ("lead", "coder", "delegate")],
        "max_depth = 1",
    )
    assert_one_problem_mentions(problems_of(tmp_path, files), "max_depth", "coder")


def test_the_spec_example_limits_are_valid(tmp_path):
    limits = "\n".join([
        "max_depth = 1", "max_fanout = 3", "max_concurrent = 3", "max_agents_total = 8",
        "max_turns_per_child = 30", "child_timeout_s = 240", "max_result_chars = 20000", "read_wait_max_s = 120",
    ])  # fmt: skip
    assert problems_of(tmp_path, {"team.toml": MANAGER_WORKER + "\n[limits]\n" + limits + "\n", **ROLE_FILES}) == []


# --- coupling: team tools are HIVE's to add ----------------------------------------------


@pytest.mark.parametrize("tool", ["delegate", "send_message", "read_messages"])
def test_rejects_team_tools_in_valves_or_role_tools(tmp_path, tool):
    in_valves = problems_of(tmp_path / "a", {}, valves=f'tools = ["read", "{tool}"]\n')
    text = MANAGER_WORKER.replace('tools = ["read", "bash", "grep"]', f'tools = ["read", "{tool}"]')
    in_role = problems_of(tmp_path / "b", {"team.toml": text, **ROLE_FILES})
    assert_one_problem_mentions(in_valves, tool, "team tool")
    assert_one_problem_mentions(in_role, "checker", tool, "team tool")


# --- rule 11: extensions may not build agents ---------------------------------------------


@pytest.mark.parametrize("tool", ["delegate", "send_message", "read_messages"])
def test_rejects_extension_registering_team_tool(tmp_path, tool):
    source = (
        "export default function (pi) {\n"
        f'  pi.registerTool({{ name: "{tool}", label: "x", description: "x", parameters: {{}},\n'
        "    async execute() { return { content: [] }; } });\n}\n"
    )
    problems = problems_of(tmp_path, {"extensions/team.ts": source}, valves='tools = ["read"]\n')
    assert_one_problem_mentions(problems, "extensions/team.ts", tool, "team.toml")


@pytest.mark.parametrize(
    "source",
    [
        'import { createAgentSession } from "@earendil-works/pi-coding-agent";\nexport default function (pi) {}\n',
        "export default async function (pi) { const sdk = await import('x'); await sdk.createAgentSession({}); }\n",
        "export default function (pi) { const f = globalThis['createAgentSession']; }\n",
    ],
    ids=["import", "member-call", "string-literal"],
)
def test_rejects_create_agent_session_in_extension(tmp_path, source):
    problems = problems_of(tmp_path, {"extensions/spawn.ts": source})
    assert_one_problem_mentions(problems, "extensions/spawn.ts", "createAgentSession", "team.toml")


def test_create_agent_session_in_a_comment_is_not_a_use(tmp_path):
    source = "// never call createAgentSession here\nexport default function (pi) {}\n"
    assert problems_of(tmp_path, {"extensions/quiet.ts": source}) == []


# --- rule 12: prompts that name a role file must ship it ---------------------------------


def test_a_prompt_naming_a_missing_role_file_is_rejected(tmp_path):
    files = {"team.toml": MANAGER_WORKER, **ROLE_FILES, "APPEND_SYSTEM.md": "Ask agents/reviewer.md for a review.\n"}
    assert_one_problem_mentions(problems_of(tmp_path, files), "APPEND_SYSTEM.md", "agents/reviewer.md")


def test_a_prompt_naming_a_shipped_role_file_is_fine(tmp_path):
    files = {"team.toml": MANAGER_WORKER, **ROLE_FILES, "APPEND_SYSTEM.md": "See agents/worker.md.\n"}
    assert problems_of(tmp_path, files) == []


# --- shapes (D4) ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "edges, shape",
    [
        ([], "single"),
        ([("main", "worker", "delegate"), ("main", "checker", "delegate")], "manager-worker"),
        ([("main", "lead", "delegate"), ("lead", "coder", "delegate"), ("lead", "tester", "delegate")], "hierarchical"),
        ([("main", "critic", "message"), ("main", "tester", "message"), ("critic", "tester", "message")], "peer"),
        ([("main", "general", "delegate"), ("general", "general", "delegate")], "self-decomposing"),
        ([("main", "worker", "delegate"), ("main", "critic", "message")], "mixed"),
        ([("main", "worker", "delegate"), ("worker", "worker", "delegate"), ("main", "checker", "delegate")], "mixed"),
    ],
    ids=["single", "manager-worker", "hierarchical", "peer", "self-decomposing", "mixed-modes", "mixed-self-edge"],
)
def test_derives_each_shape(edges, shape):
    assert derive_shape(tuple(Edge(source, target, mode) for source, target, mode in edges)) == shape


def test_the_layout_carries_the_derived_shape(tmp_path):
    files = team_files(
        {"lead": ["read"], "coder": ["read"], "tester": ["read"]},
        [("main", "lead", "delegate"), ("lead", "coder", "delegate"), ("lead", "tester", "delegate")],
        "max_depth = 2",
    )
    candidate = write_candidate(tmp_path / "cand", files)
    layout = read_layout(candidate.root)
    assert layout.problems == ()
    assert layout.team.shape == "hierarchical"


# --- compiling the team into a plan (step 5: §3 Build, D5, D9, D10) -----------------------

COMPILE_MODEL = ModelSpec(provider="openai", id="gpt-5-nano", thinking="medium")
MANAGER_WORKER_FILES = {"team.toml": MANAGER_WORKER, **ROLE_FILES}
HIERARCHICAL_FILES = team_files(
    {"lead": ["read", "ls"], "coder": ["read", "bash", "edit", "write"], "tester": ["read", "bash"]},
    [("main", "lead", "delegate"), ("lead", "coder", "delegate"), ("lead", "tester", "delegate")],
    "max_depth = 2",
)
PEER_FILES = team_files(
    {"critic": ["read", "grep"], "tester": ["read", "bash"]},
    [("main", "critic", "message"), ("main", "tester", "message"), ("critic", "tester", "message")],
)
SELF_DECOMPOSING_FILES = team_files(
    {"general": ["read", "bash", "edit", "write"]},
    [("main", "general", "delegate"), ("general", "general", "delegate")],
    "max_depth = 2",
)


def build_team(tmp_path: Path, files: dict[str, str] = MANAGER_WORKER_FILES, model: ModelSpec = COMPILE_MODEL,
               valves: str = 'tools = ["read", "bash", "edit", "write"]\n', **settings):  # fmt: skip
    candidate = write_candidate(tmp_path / "cand", files, valves=valves)
    return PiAdapter().build(candidate, model, {"pi_bin": "pi", **settings}), candidate


def flag_values(argv, flag: str) -> list[str]:
    argv = list(argv)
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == flag]


def test_no_team_candidate_has_no_plan(tmp_path):
    agent, _ = build_team(tmp_path, files={})
    assert agent.team is None
    assert str(TEAM_RUNTIME) not in agent.options


def test_build_adds_team_tools_and_runtime_to_main(tmp_path):
    agent, _ = build_team(tmp_path)
    assert flag_values(agent.options, "--tools") == ["read,bash,edit,write,delegate"]
    assert flag_values(agent.options, "-e") == [str(TEAM_RUNTIME.resolve())]
    assert agent.team.main.tools == ("read", "bash", "edit", "write", "delegate")
    assert agent.team.main.delegates == ("checker", "worker")
    assert agent.team.main.peers == ()


def test_main_with_message_edges_gets_the_message_tools_and_no_delegate(tmp_path):
    agent, _ = build_team(tmp_path, files=PEER_FILES)
    assert flag_values(agent.options, "--tools") == ["read,bash,edit,write,send_message,read_messages"]
    assert agent.team.main.peers == ("critic", "tester")


def test_main_with_no_tools_valve_still_gets_its_team_tools(tmp_path):
    agent, _ = build_team(tmp_path, valves="tools = []\n")
    assert flag_values(agent.options, "--tools") == ["delegate"]
    assert "--no-tools" not in agent.options


def test_the_runtime_loads_before_the_candidates_own_extensions(tmp_path):
    # Pi loads -e files in order, so HIVE's runtime copies its plan and environment before any
    # candidate code runs in the process (adversarial review, 2026-12-07).
    files = {**MANAGER_WORKER_FILES, "extensions/guard.ts": "export default function (pi) {}\n"}
    agent, candidate = build_team(tmp_path, files=files)
    assert flag_values(agent.options, "-e") == [str(TEAM_RUNTIME.resolve()), str(candidate.root / "extensions/guard.ts")]
    # The runtime is HIVE's, not the candidate's: it is not in the candidate's load report.
    assert [extension.relative for extension in agent.extensions] == ["extensions/guard.ts"]


def test_child_argv_has_isolation_flags_thinking_offline(tmp_path):
    agent, candidate = build_team(tmp_path)
    assert agent.team.role("worker").argv == (
        "--mode", "json", "-p", *ISOLATION_FLAGS, "--offline", "--thinking", "medium",
        "--tools", "read,bash,edit,write",
        "--system-prompt", "", "--append-system-prompt", str(candidate.root / "agents/worker.md"),
    )  # fmt: skip
    online, _ = build_team(tmp_path / "online", offline=False)
    assert "--offline" not in online.team.role("worker").argv
    assert flag_values(online.team.role("checker").argv, "--thinking") == ["medium"]


def test_child_argv_follows_mains_flags_up_to_the_model(tmp_path):
    """Main and every helper share the same leading flags, so the two can't drift apart."""
    agent, _ = build_team(tmp_path)
    head = agent.options[: agent.options.index("--model")]
    for role in agent.team.roles:
        assert role.argv[: len(head)] == head


@pytest.mark.parametrize("files", [MANAGER_WORKER_FILES, HIERARCHICAL_FILES, PEER_FILES, SELF_DECOMPOSING_FILES],
                         ids=["manager-worker", "hierarchical", "peer", "self-decomposing"])  # fmt: skip
def test_child_argv_has_no_model_and_no_no_session(tmp_path, files):
    agent, _ = build_team(tmp_path, files=files)
    for role in agent.team.roles:
        for argv in (role.argv, role.leaf_argv):
            assert "--model" not in argv and "--models" not in argv
            assert "--no-session" not in argv
            # The runtime adds the session dir and the task; neither is the plan's to fix.
            assert "--session-dir" not in argv
            assert argv[-2] == "--append-system-prompt" or argv[-2] == "-e"


def test_leaf_role_argv_has_no_runtime_extension(tmp_path):
    agent, _ = build_team(tmp_path, files=HIERARCHICAL_FILES)
    runtime = str(TEAM_RUNTIME.resolve())
    lead, coder, tester = (agent.team.role(name) for name in ("lead", "coder", "tester"))
    assert flag_values(lead.argv, "-e") == [runtime]
    assert flag_values(lead.argv, "--tools") == ["read,ls,delegate"]
    assert lead.delegates == ("coder", "tester")
    for leaf in (coder, tester):
        assert "-e" not in leaf.argv
        assert leaf.leaf_argv == leaf.argv
        assert leaf.tools == tuple(flag_values(leaf.argv, "--tools")[0].split(","))


def test_a_self_decomposing_role_has_a_leaf_form_without_delegate(tmp_path):
    """At max_depth the runtime starts the leaf form: no delegate tool and no runtime (§3 Guards)."""
    agent, _ = build_team(tmp_path, files=SELF_DECOMPOSING_FILES)
    general = agent.team.role("general")
    assert flag_values(general.argv, "--tools") == ["read,bash,edit,write,delegate"]
    assert flag_values(general.argv, "-e") == [str(TEAM_RUNTIME.resolve())]
    assert flag_values(general.leaf_argv, "--tools") == ["read,bash,edit,write"]
    assert "-e" not in general.leaf_argv


def test_peers_keep_their_message_tools_and_runtime_at_any_depth(tmp_path):
    agent, _ = build_team(tmp_path, files=PEER_FILES)
    critic = agent.team.role("critic")
    assert flag_values(critic.argv, "--tools") == ["read,grep,send_message,read_messages"]
    assert flag_values(critic.argv, "-e") == [str(TEAM_RUNTIME.resolve())]
    assert critic.leaf_argv == critic.argv
    assert critic.peers == ("main", "tester")


def test_a_role_with_no_built_in_tools_gets_only_its_team_tools(tmp_path):
    files = team_files({"general": []}, [("main", "general", "delegate"), ("general", "general", "delegate")],
                       "max_depth = 2")  # fmt: skip
    agent, _ = build_team(tmp_path, files=files)
    general = agent.team.role("general")
    assert flag_values(general.argv, "--tools") == ["delegate"]
    assert "--tools" not in general.leaf_argv and "--no-tools" in general.leaf_argv


def test_rejects_child_timeout_not_below_trial_timeout(tmp_path):
    """Rule 10: child_timeout_s < [agent] timeout_s - 20, so main can still answer after its children die."""
    with pytest.raises(ValueError, match="child_timeout_s"):
        build_team(tmp_path / "equal", timeout_s=260)  # 240 is not below 260 - 20
    agent, _ = build_team(tmp_path / "ok", timeout_s=261)
    assert agent.team.limits.child_timeout_s == 240


def test_the_plan_json_carries_everything_the_runtime_reads(tmp_path):
    agent, candidate = build_team(tmp_path, files=HIERARCHICAL_FILES)
    plan = json.loads(agent.team.to_json())
    assert plan["schema"] == 1
    assert plan["shape"] == "hierarchical"
    assert plan["runtime"] == str(TEAM_RUNTIME.resolve())
    assert plan["limits"]["max_depth"] == 2 and plan["limits"]["max_fanout"] == 3
    assert set(plan["agents"]) == {"main", "lead", "coder", "tester"}
    assert plan["agents"]["main"]["delegates"] == ["lead"]
    assert plan["agents"]["lead"]["argv"] == list(agent.team.role("lead").argv)
    assert plan["agents"]["lead"]["description"] == "The lead."
    assert plan["agents"]["coder"]["leaf_argv"] == list(agent.team.role("coder").leaf_argv)
    assert "argv" not in plan["agents"]["main"]  # main's argv is the adapter's own
    assert agent.team.to_json() == agent.team.to_json()  # stable: sorted keys


def test_the_runtime_imports_only_node_builtins():
    """hive-team.ts runs inside the trial with no node_modules of its own (§3 Runtime)."""
    source = TEAM_RUNTIME.read_text(encoding="utf-8")
    specifiers = re.findall(r"""(?:from\s+|import\s*\(\s*|require\s*\(\s*)["']([^"']+)["']""", source)
    assert specifiers and all(specifier.startswith("node:") for specifier in specifiers), specifiers


# --- the overseer's view of a team: topology record and scope paths (step 10: §5, §6, D15) -------


def test_describe_topology_of_a_team_candidate(tmp_path):
    candidate = write_candidate(tmp_path / "c", MANAGER_WORKER_FILES)
    topology = PiAdapter().describe_topology(candidate)
    assert topology["shape"] == "manager-worker"
    assert [role["name"] for role in topology["roles"]] == ["checker", "worker"]
    assert topology["roles"][1]["tools"] == ["read", "bash", "edit", "write"]
    assert topology["edges"] == [
        {"from": "main", "to": "worker", "mode": "delegate"},
        {"from": "main", "to": "checker", "mode": "delegate"},
    ]
    assert topology["limits"]["max_fanout"] == 3
    json.dumps(topology)  # recorded as JSON in lineage.json and generations.jsonl


def test_describe_topology_of_a_single_agent_is_single(tmp_path):
    candidate = write_candidate(tmp_path / "c", {})
    assert PiAdapter().describe_topology(candidate) == {"shape": "single", "roles": [], "edges": [], "limits": None}


def scope_change(tmp_path: Path, scope: str, edit) -> list[str]:
    from hive.loop import out_of_scope_paths

    parent = write_candidate(tmp_path / "parent", MANAGER_WORKER_FILES)
    child = parent.copy_to(tmp_path / "child")
    edit(child.root)
    return out_of_scope_paths(scope, PiAdapter().scope_paths(), parent.root, child.root)


def test_topology_scoped_child_editing_system_md_is_out_of_scope(tmp_path):
    problems = scope_change(tmp_path, "topology", lambda root: (root / "SYSTEM.md").write_text("You are terse.\n"))
    assert problems == ["SYSTEM.md (added)"]


def test_topology_scope_may_edit_team_toml_and_add_or_remove_role_files(tmp_path):
    def edit(root: Path) -> None:
        (root / "team.toml").write_text(MANAGER_WORKER + "\n[limits]\nmax_fanout = 2\n")
        (root / "agents" / "reviewer.md").write_text("You review.\n")
        (root / "agents" / "checker.md").unlink()

    assert scope_change(tmp_path, "topology", edit) == []


def test_topology_scope_may_not_rewrite_an_existing_role_body(tmp_path):
    problems = scope_change(tmp_path, "topology", lambda root: (root / "agents" / "worker.md").write_text("Be fast.\n"))
    assert problems == ["agents/worker.md (modified)"]


def test_single_agent_scope_may_edit_existing_role_bodies_but_not_the_team(tmp_path):
    def edit(root: Path) -> None:
        (root / "agents" / "worker.md").write_text("Be careful.\n")
        (root / "APPEND_SYSTEM.md").write_text("Check your work.\n")

    assert scope_change(tmp_path, "single_agent", edit) == []
    problems = scope_change(tmp_path / "again", "single_agent",
                            lambda root: (root / "agents" / "reviewer.md").write_text("You review.\n"))  # fmt: skip
    assert problems == ["agents/reviewer.md (added)"]


def test_runtime_files_include_the_team_runtime():
    assert PiAdapter().runtime_files() == (TEAM_RUNTIME,)
