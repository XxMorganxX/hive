"""The overseer reads Pi's pinned API source and docs, vendored under hive/agents/pi/reference/."""

import re

import pytest

from hive.agents.pi import PiAdapter
from hive.agents.pi.surface import EXPOSED_EVENTS, IRRELEVANT_EVENTS, PI_SURFACE
from hive.agents.pi.vendor_reference import (
    NOTICE_FILE, REFERENCE_DIR, installed_pi_root, installed_version, reference_sources,
)  # fmt: skip
from hive.extensions import render_extension_guide


def vendored_files() -> set[str]:
    return {path.relative_to(REFERENCE_DIR).as_posix() for path in REFERENCE_DIR.rglob("*") if path.is_file()}


def test_extension_spec_points_the_overseer_at_the_vendored_reference():
    assert PiAdapter().extension_spec().reference_dir == REFERENCE_DIR
    assert "context/reference/" in render_extension_guide(PiAdapter().extension_spec())


def test_reference_holds_the_api_declarations_docs_and_examples():
    files = vendored_files()
    for expected in (
        "types/pi-coding-agent/dist/core/extensions/types.d.ts",
        "types/pi-coding-agent/dist/index.d.ts",
        "types/pi-agent-core/dist/types.d.ts",
        "types/pi-ai/dist/types.d.ts",
        "docs/extensions.md",
        "docs/settings.md",
        "docs/compaction.md",
        "docs/skills.md",
        "docs/prompt-templates.md",
        "examples/extensions/structured-output.ts",
        "examples/extensions/subagent/index.ts",
    ):
        assert expected in files, expected


def test_reference_leaves_out_generated_catalogs_and_build_output():
    files = vendored_files()
    assert not [name for name in files if name.endswith((".generated.d.ts", ".wasm", "package-lock.json"))]
    assert not [name for name in files if "/build/" in name]


def test_notice_names_the_version_the_source_and_the_license():
    notice = (REFERENCE_DIR / NOTICE_FILE).read_text()
    assert "0.75.3" in notice
    assert "@earendil-works/pi-coding-agent" in notice
    assert "MIT License" in notice and "Permission is hereby granted" in notice


def test_vendored_reference_is_byte_identical_to_the_installed_pi():
    root = installed_pi_root()
    if root is None:
        pytest.skip("needs the installed pi")
    if installed_version(root) != "0.75.3":
        pytest.skip(f"installed pi is {installed_version(root)}, not the pinned 0.75.3")
    sources = reference_sources(root)
    assert vendored_files() - {NOTICE_FILE} == set(sources)
    for relative, source in sources.items():
        assert (REFERENCE_DIR / relative).read_bytes() == source.read_bytes(), relative


# --- the HIVE preface: every event and method, with what it does in a headless run -------------


def preface() -> str:
    return PiAdapter().extension_spec().api_reference


def test_preface_has_a_row_for_every_event():
    rows = set(re.findall(r'^\| `pi\.on\("(\w+)"\)`', preface(), re.M))
    assert rows == set(EXPOSED_EVENTS) | set(IRRELEVANT_EVENTS)
    assert len(rows) == 29


def test_preface_has_a_row_for_every_method():
    methods = {entry.name for entry in PI_SURFACE.entries if entry.name.startswith("pi.") and "(" not in entry.name}
    rows = set(re.findall(r"^\| `(pi\.\w+)`", preface(), re.M))
    assert rows == methods


def test_preface_points_to_the_full_reference_and_stays_a_preface():
    text = preface()
    assert "context/reference/" in text
    assert "types/pi-coding-agent/dist/core/extensions/types.d.ts" in text
    assert len(text.splitlines()) <= 300


def test_preface_states_the_headless_behaviours_the_old_excerpt_got_wrong():
    text = preface()
    # Compaction is checked when the run ends, not as the context grows mid-run.
    assert "after the final answer" in text
    # ctx.compact() aborts the run in progress.
    assert "ctx.compact()" in text and "aborts" in text
    # message_end can rewrite the finished message, tool calls included.
    assert "tool calls" in text
    # Unverified claims are labelled as such.
    assert "unverified" in text
