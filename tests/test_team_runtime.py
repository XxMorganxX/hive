"""HIVE's team runtime (hive/agents/pi/team/hive-team.ts), tested in Node.

The runtime is TypeScript that Pi loads, so its tests are `node --test` tests in
tests/node/hive_team.test.ts, with tests/fakes/fake_pi_child.mjs standing in for each helper
`pi` process (no model, no Pi). This module runs that suite once and reports every Node test
as its own pytest case, so the default `uv run pytest` covers the runtime. It skips without
Node >= 22.6 (the first Node that can strip TypeScript types).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE_SUITE = ROOT / "tests" / "node" / "hive_team.test.ts"
MIN_NODE = (22, 6)
# Type stripping is on by default from Node 23.6; before that it needs the flag, which children
# (each fake helper loads the runtime itself) pick up through NODE_OPTIONS.
STRIP_TYPES_DEFAULT = (23, 6)

NODE_TESTS = [
    "delegate_single_returns_last_assistant_text",
    "parallel_respects_max_concurrent",
    "refuses_fanout_over_limit",
    "refuses_beyond_depth",
    "slot_files_cap_agents_across_processes",
    "a_parent_waiting_on_its_children_frees_its_running_slot",
    "child_turn_limit_kills",
    "child_deadline_kills_before_trial_deadline",
    "refuses_to_start_a_child_after_the_trial_deadline",
    "abort_kills_children",
    "truncates_result_with_marker",
    "writes_spawn_and_end_records_with_parent_links",
    "child_events_omit_streamed_message_updates",
    "child_load_failure_is_recorded",
    "child_failures_come_back_as_statuses",
    "mailbox_send_read_roundtrip",
    "send_to_all_fans_out",
    "read_messages_waits_without_model_turns",
    "stop_sentinel_terminates_read_messages",
    "peers_killed_after_grace_are_terminated_by_entry_end",
    "the_plan_and_env_are_fixed_when_the_runtime_is_created",
    "two_delegate_calls_at_once_from_one_helper_share_its_lent_slot",
    "a_stopped_helper_does_not_leak_its_childrens_running_slots",
    "a_helpers_children_must_end_before_the_helpers_own_deadline",
    "main_records_how_long_its_shutdown_waited_on_peers",
]


def node_version(node: str) -> tuple[int, int]:
    output = subprocess.run([node, "--version"], capture_output=True, text=True, check=True).stdout
    major, minor, *_ = output.strip().lstrip("v").split(".")
    return int(major), int(minor)


@pytest.fixture(scope="module")
def node_results() -> dict[str, tuple[bool, str]]:
    """Each Node test's name -> (passed, the TAP output), from one `node --test` run."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs Node")
    version = node_version(node)
    if version < MIN_NODE:
        pytest.skip(f"needs Node >= {MIN_NODE[0]}.{MIN_NODE[1]}, found {version[0]}.{version[1]}")
    env = dict(os.environ)
    if version < STRIP_TYPES_DEFAULT:
        env["NODE_OPTIONS"] = f"{env.get('NODE_OPTIONS', '')} --experimental-strip-types".strip()
    completed = subprocess.run(
        [node, "--no-warnings", "--test", "--test-reporter=tap", str(NODE_SUITE)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
    )  # fmt: skip
    output = completed.stdout + completed.stderr
    results = {}
    for match in re.finditer(r"^(ok|not ok) \d+ - (\S+)", completed.stdout, re.MULTILINE):
        results[match.group(2)] = (match.group(1) == "ok", output)
    if not results:
        pytest.fail(f"node --test ran no tests (exit {completed.returncode}):\n{output}")
    return results


def test_the_node_suite_has_exactly_the_listed_tests(node_results):
    assert sorted(node_results) == sorted(NODE_TESTS)


@pytest.mark.parametrize("name", NODE_TESTS)
def test_team_runtime(node_results, name):
    assert name in node_results, f"{name} did not run"
    passed, output = node_results[name]
    assert passed, output
