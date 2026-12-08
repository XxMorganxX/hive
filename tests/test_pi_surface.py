"""Pi's whole customization surface is classified, and the classification matches Pi itself.

Settings keys, events and methods are read from the vendored Pi reference (always present;
tests/test_pi_reference.py checks it against the installed Pi). CLI flags and environment
variables live in Pi's compiled JavaScript, which is not vendored, so those two checks need
the installed Pi and skip without it.
"""

import json
import re
from pathlib import Path

import pytest

from hive.agents.pi import PiAdapter
from hive.agents.pi.surface import PI_SURFACE, SETTINGS_FILE_KEYS, TEAM_SURFACE_NAMES
from hive.agents.pi.vendor_reference import REFERENCE_DIR, installed_pi_root
from hive.candidate import Candidate

TYPES = REFERENCE_DIR / "types" / "pi-coding-agent" / "dist" / "core"
SETTINGS_DTS = TYPES / "settings-manager.d.ts"
EXTENSION_TYPES_DTS = TYPES / "extensions" / "types.d.ts"

INTERFACE = re.compile(r"^export interface (\w+) \{\n(.*?)\n\}", re.S | re.M)
OPTIONAL_FIELD = re.compile(r"^    (\w+)\?: (.+);$", re.M)


def settings_keys(declarations: str) -> set[str]:
    """Every settings.json key in Pi's `Settings` interface, dotted down to its leaves."""
    interfaces = {name: OPTIONAL_FIELD.findall(body) for name, body in INTERFACE.findall(declarations)}

    def leaves(interface: str, prefix: str):
        for field, type_name in interfaces[interface]:
            if type_name in interfaces:
                yield from leaves(type_name, f"{prefix}{field}.")
            else:
                yield f"{prefix}{field}"

    return set(leaves("Settings", ""))


def extension_api_body() -> str:
    text = EXTENSION_TYPES_DTS.read_text()
    return text[text.index("export interface ExtensionAPI {") :].split("\n}\n", 1)[0]


def events() -> set[str]:
    return set(re.findall(r'^    on\(event: "(\w+)"', extension_api_body(), re.M))


def methods() -> set[str]:
    return set(re.findall(r"^    (\w+)[(<:?]", extension_api_body(), re.M))


def require_installed_pi() -> Path:
    root = installed_pi_root()
    if root is None:
        pytest.skip("needs the installed pi")
    return root


def names(prefix: str) -> set[str]:
    return {entry.name for entry in PI_SURFACE.entries if entry.name.startswith(prefix)}


# --- everything Pi has is classified --------------------------------------------------------


def test_every_settings_key_pi_reads_is_classified():
    keys = settings_keys(SETTINGS_DTS.read_text())
    assert "compaction.reserveTokens" in keys and "retry.provider.timeoutMs" in keys  # the parser reached leaves
    assert PI_SURFACE.unclassified(keys) == []


def test_every_extension_event_is_classified():
    found = events()
    assert len(found) == 29
    assert PI_SURFACE.unclassified(f'pi.on("{event}")' for event in found) == []


def test_every_extension_api_method_is_classified():
    found = methods()
    assert {"on", "registerTool", "setModel", "events"} <= found
    assert PI_SURFACE.unclassified(f"pi.{name}" for name in found) == []


def test_every_cli_flag_is_classified():
    args_js = (require_installed_pi() / "dist" / "cli" / "args.js").read_text()
    flags = set(re.findall(r'arg === "(--[a-z-]+)"', args_js))
    assert "--model" in flags
    assert PI_SURFACE.unclassified(flags) == []


def test_every_pi_environment_variable_is_classified():
    root = require_installed_pi()
    packages = [root / "dist", *(root / "node_modules" / "@earendil-works").glob("pi-*/dist")]
    variables = set()
    for package in packages:
        for path in package.rglob("*.js"):
            text = path.read_text(errors="replace")
            variables.update(re.findall(r"process\.env\.(PI_[A-Z_]+)", text))
            variables.update(f"PI_{name}" for name in re.findall(r"\$\{APP_NAME\.toUpperCase\(\)\}_(\w+)`", text))
    assert {"PI_CODING_AGENT_DIR", "PI_CODING_AGENT_SESSION_DIR", "PI_CACHE_RETENTION"} <= variables
    assert PI_SURFACE.unclassified(variables) == []


# --- and nothing the table names is stale -----------------------------------------------------


def test_every_classified_setting_exists_in_pi():
    keys = settings_keys(SETTINGS_DTS.read_text())
    flags_events_methods_env = {
        entry.name
        for entry in PI_SURFACE.entries
        if entry.name.startswith(("-", "pi.", "PI_")) or entry.name in TEAM_SURFACE_NAMES
    }
    classified_settings = {entry.name for entry in PI_SURFACE.entries} - flags_events_methods_env
    assert classified_settings - keys == set()


def test_every_classified_event_and_method_exists_in_pi():
    assert {name[len('pi.on("') : -2] for name in names('pi.on("')} == events()
    assert {name[len("pi.") :] for name in names("pi.") if not name.startswith('pi.on("')} == methods()


# --- the table and the adapter agree ----------------------------------------------------------


def test_the_exposed_settings_are_exactly_the_ones_a_candidate_may_set():
    exposed = {entry.name for entry in PI_SURFACE.entries if entry.status == "expose" and entry.reason == "settings.json"}
    assert exposed == set(SETTINGS_FILE_KEYS)


def test_a_settings_file_with_every_exposed_key_is_valid(tmp_path):
    settings = {
        "compaction": {"enabled": False, "reserveTokens": 8192, "keepRecentTokens": 10000},
        "steeringMode": "all",
        "followUpMode": "one-at-a-time",
        "shellCommandPrefix": "set -o pipefail",
        "shellPath": "/bin/bash",
        "images": {"autoResize": False, "blockImages": True},
    }
    root = tmp_path / "c"
    root.mkdir()
    (root / "candidate.toml").write_text('schema_version = 1\nagent = "pi"\ndescription = "t"\n')
    (root / "settings.json").write_text(json.dumps(settings))
    assert PiAdapter().validate(Candidate.load(root)) == []


def test_every_lock_names_its_principle():
    for entry in PI_SURFACE.entries:
        if entry.status == "lock":
            assert entry.reason.split(":")[0] in ("P3", "P12", "isolation", "run"), entry


def test_valves_doc_lists_every_lock_as_the_surface_renders_it():
    valves = PiAdapter().describe_valves()
    assert "## Not editable" in valves
    assert PI_SURFACE.render_locks() in valves


def test_valves_doc_names_every_exposed_setting():
    valves = PiAdapter().describe_valves()
    for key in SETTINGS_FILE_KEYS:
        assert f"`{key}`" in valves, key


# --- the team surface (tasks/pi-team-topologies.md §6) ------------------------------------------


def test_valves_md_lists_topology_first():
    valves = PiAdapter().describe_valves()
    headings = re.findall(r"^## (.+)$", valves, flags=re.MULTILINE)
    assert headings[0] == "Topology: who does the work"
    topology = valves.split("## Topology: who does the work", 1)[1].split("\n## ", 1)[0]
    for text in ("`team.toml`", "`agents/<role>.md`", "`delegate`", "`send_message`", "`read_messages`",
                 "`max_depth`", "`max_fanout`", "`max_concurrent`", "`max_agents_total`", "`max_turns_per_child`",
                 "`child_timeout_s`", "`max_result_chars`", "`read_wait_max_s`", "manager-worker", "hierarchical",
                 "self-decomposing", "`team_violation`", "`model_mismatch`", "`load_failed`", "harnesses/pi-team-"):
        assert text in topology, text


def test_surface_locks_rendered():
    team_locks = {entry.name for entry in PI_SURFACE.entries if entry.name in TEAM_SURFACE_NAMES}
    assert team_locks == set(TEAM_SURFACE_NAMES)
    assert all(entry.status == "lock" for entry in PI_SURFACE.entries if entry.name in TEAM_SURFACE_NAMES)
    rendered = PI_SURFACE.render_locks()
    for name in TEAM_SURFACE_NAMES:
        assert f"- `{name}`:" in rendered, name
    assert rendered in PiAdapter().describe_valves()


def test_extension_guide_says_extensions_may_not_build_agents():
    from hive.agents.pi.adapter import pi_extension_spec
    from hive.extensions import render_extension_guide

    guide = render_extension_guide(pi_extension_spec())
    assert "createAgentSession" in guide and "team.toml" in guide
