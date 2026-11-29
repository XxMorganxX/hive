"""The controller's mechanical justification check (tasks/harness2-adoptions.md §3)."""

import os
from pathlib import Path

import pytest

from hive.citations import CITABLE_ROOTS, check_citations, describe_citation_rule
from hive.overseers.claude_code.overseer import ATTEMPTS_DIR, CONTEXT_DIR, EVIDENCE_DIR

TASK_DIRS = {"q1": "q1", "q-2": "q-2"}


@pytest.fixture
def workspace(tmp_path) -> Path:
    root = tmp_path / "workspace"
    (root / "context" / "evidence" / "q1" / "1" / "trace").mkdir(parents=True)
    (root / "context" / "evidence" / "q1" / "1" / "trace" / "session.jsonl").write_text("{}\n")
    (root / "context" / "evidence" / "q-2" / "1").mkdir(parents=True)
    (root / "context" / "evidence" / "q-2" / "1" / "outcome.json").write_text("{}\n")
    (root / "context" / "attempts" / "gen-001" / "evidence" / "q1" / "1").mkdir(parents=True)
    (root / "context" / "attempts" / "gen-001" / "diff.patch").write_text("")
    (root / "context" / "report.json").write_text("{}")
    (root / "candidate").mkdir()
    (root / "candidate" / "SYSTEM.md").write_text("x")
    return root


def rationale(observed: str, changed: str = "Appended a reminder.") -> str:
    return f"## Observed\n{observed}\n\n## Changed\n{changed}\n\n## Why it should transfer\nBecause.\n"


def test_a_rationale_with_no_citation_is_unjustified(workspace):
    result = check_citations(rationale("Answers lacked the marker."), workspace, TASK_DIRS)
    assert not result.justified
    assert "cites no evidence" in result.problem


def test_a_rationale_without_an_observed_section_is_unjustified(workspace):
    result = check_citations("I changed the prompt. See context/evidence/q1/1/trace/session.jsonl", workspace, TASK_DIRS)
    assert not result.justified
    assert "Observed" in result.problem


def test_a_citation_outside_the_observed_section_does_not_count(workspace):
    result = check_citations(rationale("Nothing cited.", changed="see context/evidence/q1/1"), workspace, TASK_DIRS)
    assert not result.justified


def test_a_valid_citation_justifies_and_records_its_task(workspace):
    result = check_citations(rationale("Lost the marker: context/evidence/q1/1/trace/session.jsonl."), workspace,
                             TASK_DIRS)  # fmt: skip
    assert result.justified
    assert result.citations == ("context/evidence/q1/1/trace/session.jsonl",)
    assert result.task_ids == ("q1",)


@pytest.mark.parametrize("suffix", [":12", ":12-30", "#L12", "#L12-L30"])
def test_a_citation_may_carry_a_line_range(workspace, suffix):
    cited = f"context/evidence/q1/1/trace/session.jsonl{suffix}"
    result = check_citations(rationale(f"See `{cited}`."), workspace, TASK_DIRS)
    assert result.justified
    assert result.citations == (cited,)


def test_a_citation_to_a_nonexistent_path_is_unjustified(workspace):
    result = check_citations(rationale("See context/evidence/q1/1/trace/session.jsonl and context/evidence/q9/1."),
                             workspace, TASK_DIRS)  # fmt: skip
    assert not result.justified
    assert "context/evidence/q9/1" in result.problem


def test_a_citation_that_climbs_out_of_context_is_unjustified(workspace):
    result = check_citations(rationale("See context/evidence/../../candidate/SYSTEM.md"), workspace, TASK_DIRS)
    assert not result.justified
    assert "outside" in result.problem


def test_a_citation_through_a_link_that_leaves_context_is_unjustified(workspace):
    os.symlink("../../candidate", workspace / "context" / "evidence" / "escape")
    result = check_citations(rationale("See context/evidence/escape/SYSTEM.md"), workspace, TASK_DIRS)
    assert not result.justified
    assert "outside" in result.problem


def test_attempt_evidence_is_citable_and_records_its_task(workspace):
    result = check_citations(rationale("Before/after: context/attempts/gen-001/evidence/q1/1 and "
                                       "context/evidence/q-2/1/outcome.json"), workspace, TASK_DIRS)  # fmt: skip
    assert result.justified
    assert result.task_ids == ("q-2", "q1")


def test_an_attempts_diff_is_citable_but_names_no_task(workspace):
    result = check_citations(rationale("Tried before: context/attempts/gen-001/diff.patch"), workspace, TASK_DIRS)
    assert result.justified
    assert result.task_ids == ()


def test_other_context_files_are_not_citations(workspace):
    # Mentioning the report is fine, but it is a summary, not evidence: it neither counts nor fails.
    result = check_citations(rationale("context/report.json shows q1 failing."), workspace, TASK_DIRS)
    assert not result.justified
    assert "cites no evidence" in result.problem


def test_the_citable_roots_are_the_claude_code_workspace_layout():
    assert set(CITABLE_ROOTS) == {f"{CONTEXT_DIR}/{EVIDENCE_DIR}", f"{CONTEXT_DIR}/{ATTEMPTS_DIR}"}


def test_the_citation_rule_tells_the_overseer_what_is_rejected():
    text = describe_citation_rule()
    assert "context/evidence/" in text and "context/attempts/" in text
    assert "rejected" in text
