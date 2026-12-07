"""Tests for the workspace_questions suite: fixture loading, its limits and answer grading.

The P2 checks on every shipped task run in test_suite_tasks.py. Answer parsing itself is
shared with exact_answer and covered in depth by test_exact_answer_suite.py.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from hive.contracts import SPLITS, AgentResult, Suite, Task, Usage
from hive.suites.answer_matching import GRADING_RULES_FILE
from hive.suites.task_checks import split_problems
from hive.suites.workspace_questions import WorkspaceQuestionsSuite
from hive.suites.workspace_questions.suite import DEFAULT_TASKS_DIR, MAX_FIXTURE_BYTES, MIN_FIXTURE_FILES


def completed(text: str) -> AgentResult:
    return AgentResult(status="completed", final_text=text, usage=Usage(), wall_clock_s=0.1)


def all_tasks(suite) -> list[Task]:
    return [task for split in SPLITS for task in suite.tasks(split)]


def write_task(tasks_dir: Path, task_id: str = "count_rows", *, files=None, **fields) -> Path:
    task_dir = tasks_dir / task_id
    config = {"id": task_id, "split": "search", "difficulty": "easy", "theme": "records", "question": "How many rows?",
              "answers": ["3"], "numeric": True}  # fmt: skip
    config.update(fields)
    (task_dir / "files").mkdir(parents=True)
    lines = [f"{key} = {json.dumps(value)}" for key, value in config.items() if value is not None]
    (task_dir / "task.toml").write_text("\n".join(lines) + "\n")
    files = files if files is not None else {"data/rows.csv": "a\n1\n2\n3\n", "notes.md": "Count data rows.\n"}
    for relative, text in files.items():
        (task_dir / "files" / relative).parent.mkdir(parents=True, exist_ok=True)
        (task_dir / "files" / relative).write_text(text)
    (task_dir / "reference.py").write_text("print(3)\n")
    return task_dir


@pytest.fixture(scope="module")
def suite() -> WorkspaceQuestionsSuite:
    return WorkspaceQuestionsSuite()


@pytest.fixture
def custom(tmp_path):
    write_task(tmp_path)
    suite = WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})
    return suite, suite.tasks("search")[0]


# ---------------------------------------------------------------- shipped data and contract shape


def test_suite_satisfies_the_suite_protocol(suite):
    assert isinstance(suite, Suite)
    assert suite.name == "workspace_questions"


def test_suite_ships_its_final_fifty_tasks_in_stratified_splits(suite):
    sizes = {split: len(suite.tasks(split)) for split in SPLITS}
    assert sizes == {"search": 30, "validation": 8, "heldout": 12}
    assert split_problems("workspace_questions") == []


def test_splits_are_disjoint_by_task_id(suite):
    ids = [task.id for task in all_tasks(suite)]
    assert len(ids) == len(set(ids)) == 50


def test_fixture_tree_maps_onto_workspace_files_at_the_same_paths(suite):
    task = next(task for task in all_tasks(suite) if task.id == "incident_error_count")
    files_dir = DEFAULT_TASKS_DIR / "incident_error_count" / "files"
    expected = {p.relative_to(files_dir).as_posix() for p in files_dir.rglob("*") if p.is_file()}
    assert set(task.workspace_files) == expected
    assert "logs/app.log.1" in task.workspace_files


def test_instruction_holds_the_question_and_the_answer_format(suite):
    for task in all_tasks(suite):
        assert "$" not in task.instruction
        assert "ANSWER: <answer>" in task.instruction
        question = tomllib.loads((DEFAULT_TASKS_DIR / task.id / "task.toml").read_text())["question"].strip()
        assert question in task.instruction


def test_describe_includes_the_shared_grading_rules_and_no_task_data(suite):
    description = suite.describe()
    assert "{answer_grading_rules}" not in description
    assert GRADING_RULES_FILE.read_text().strip() in description
    for task_dir in DEFAULT_TASKS_DIR.iterdir():
        if not task_dir.is_dir():
            continue
        config = tomllib.loads((task_dir / "task.toml").read_text())
        assert task_dir.name not in description
        assert config["question"].strip() not in description
        for answer in config["answers"]:
            assert f" {answer.lower()} " not in description.lower()


def test_metric_is_accuracy(suite):
    assert suite.metric().name == "accuracy"
    assert suite.metric().description.strip()


# ---------------------------------------------------------------- grading


def test_correct_answer_scores_one_in_any_accepted_markup(custom, tmp_path):
    suite, task = custom
    for text in ("ANSWER: 3", "Reasoning...\n**ANSWER:** 3.0", "> answer: `3`"):
        assert suite.grade(task, completed(text), tmp_path).reward == 1.0, text


def test_wrong_answer_scores_zero_and_detail_echoes_only_the_agent(custom, tmp_path):
    suite, task = custom
    result = suite.grade(task, completed("ANSWER: 4"), tmp_path)
    assert result.reward == 0.0
    assert result.detail == 'parsed answer "4": incorrect'


def test_missing_answer_line_scores_zero(custom, tmp_path):
    suite, task = custom
    result = suite.grade(task, completed("I think it is 3"), tmp_path)
    assert result.reward == 0.0 and result.detail == 'no "ANSWER:" line found'


def test_the_workdir_plays_no_part_in_grading(custom, tmp_path):
    suite, task = custom
    (tmp_path / "ANSWER.txt").write_text("ANSWER: 3")
    assert suite.grade(task, completed("nothing"), tmp_path).reward == 0.0


def test_grading_an_unknown_task_raises(suite, tmp_path):
    with pytest.raises(ValueError, match="no_such_task"):
        suite.grade(Task(id="no_such_task", split="search", instruction="x"), completed("ANSWER: 1"), tmp_path)


# ---------------------------------------------------------------- task data validation


def test_rejects_fixtures_over_the_size_ceiling(tmp_path):
    write_task(tmp_path, files={"a.log": "x" * MAX_FIXTURE_BYTES, "b.md": "y"})
    with pytest.raises(ValueError, match="ceiling"):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})


def test_accepts_fixtures_exactly_at_the_ceiling(tmp_path):
    write_task(tmp_path, files={"a.log": "x" * (MAX_FIXTURE_BYTES - 1), "b.md": "y"})
    assert WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)}).tasks("search")


def test_rejects_too_few_fixture_files(tmp_path):
    write_task(tmp_path, files={"only.csv": "a\n"})
    assert MIN_FIXTURE_FILES == 2
    with pytest.raises(ValueError, match="at least"):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})


def test_rejects_a_fixture_that_is_not_utf8(tmp_path):
    task_dir = write_task(tmp_path)
    (task_dir / "files" / "blob.bin").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValueError, match="UTF-8"):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})


def test_rejects_a_symlinked_fixture(tmp_path):
    task_dir = write_task(tmp_path)
    (task_dir / "files" / "link.md").symlink_to(task_dir / "task.toml")
    with pytest.raises(ValueError, match="symbolic link"):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"difficulty": None}, "difficulty"),
        ({"theme": None}, "'theme' is required"),
        ({"theme": "spreadsheets"}, "theme 'spreadsheets'"),
        ({"question": ""}, "question"),
        ({"answers": []}, "answers"),
        ({"answers": ["three"]}, "plain number"),
        ({"numeric": "yes"}, "numeric"),
        ({"split": "train"}, "split"),
        ({"answer": ["3"]}, "unknown"),
    ],
)
def test_rejects_bad_task_fields(tmp_path, fields, message):
    write_task(tmp_path, **fields)
    with pytest.raises(ValueError, match=message):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})


def test_rejects_a_task_without_reference_py(tmp_path):
    (write_task(tmp_path) / "reference.py").unlink()
    with pytest.raises(ValueError, match="reference.py"):
        WorkspaceQuestionsSuite({"tasks_dir": str(tmp_path)})
