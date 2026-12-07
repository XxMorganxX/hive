"""The workspace_questions suite: answer one question whose answer is spread across several files.

The workdir starts with a small tree of fixture files (logs, CSVs, JSON/TOML/INI configs,
notes), and the question can only be answered by finding the relevant files and combining
what they say. That leans on multi-step tool use and context handling, which exact_answer's
self-contained questions do not. The agent ends its reply with `ANSWER: <x>`, graded by the
same normalized exact match as exact_answer (hive/suites/answer_matching.py).

Accepted answers stay inside this module; a `Task` carries only the instruction and the
fixtures, and grader feedback reports what the agent said, never what was expected (P2, P10).

Task data lives in tasks/<task-id>/ (AUTHORING.md is the full format):
    task.toml     id, split, difficulty, theme, question, answers, numeric
    files/        the fixture tree, written into the workdir at the same relative paths
    reference.py  computes the answer from the fixtures alone; used only by tests (P2)
"""

from __future__ import annotations

import string
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive.contracts import AgentResult, Grade, MetricSpec, Split, Task
from hive.suites.answer_matching import AnswerKey, answer_key, expand_grading_rules, grade_answer_line
from hive.suites.task_dirs import (
    TASK_TOML,
    read_task_toml,
    read_text_tree,
    required_difficulty,
    required_text,
    task_directories,
)

PACKAGE_DIR = Path(__file__).parent
DEFAULT_TASKS_DIR = PACKAGE_DIR / "tasks"
INSTRUCTION_TEMPLATE = PACKAGE_DIR / "instruction_template.md"
DESCRIPTION = PACKAGE_DIR / "DESCRIPTION.md"
METRIC_DESCRIPTION = PACKAGE_DIR / "metric_description.md"

FILES_DIR = "files"
REFERENCE_FILE = "reference.py"
TASK_FILES = (TASK_TOML, FILES_DIR, REFERENCE_FILE)
TASK_KEYS = ("id", "split", "difficulty", "theme", "question", "answers", "numeric")
# What a task's workspace is; each task.toml names one. Used only to spread kinds of workspace across
# splits (hive/suites/split_dealing.py); AUTHORING.md says what each covers.
THEMES = ("logs", "config", "code", "finance", "records")
# Total UTF-8 size of one task's fixtures. Big enough for logs that don't fit in one glance,
# small enough that a trial's trace and the overseer's evidence stay manageable.
MAX_FIXTURE_BYTES = 256_000
# The suite is about combining files; one file is an exact_answer question with extra steps.
MIN_FIXTURE_FILES = 2


@dataclass(frozen=True)
class _TaskData:
    """Everything the suite knows about one task. Only `task` ever leaves the suite."""

    task: Task
    key: AnswerKey
    difficulty: str


def load_fixtures(task_dir: Path) -> dict[str, str]:
    """A task's files/ tree as Task.workspace_files, after the size and count rules."""
    task_id = task_dir.name
    files_dir = task_dir / FILES_DIR
    if not files_dir.is_dir() or files_dir.is_symlink():
        raise ValueError(f"task {task_id!r}: {FILES_DIR}/ must be a directory")
    fixtures = read_text_tree(files_dir, task_id)
    if len(fixtures) < MIN_FIXTURE_FILES:
        raise ValueError(f"task {task_id!r}: {FILES_DIR}/ must hold at least {MIN_FIXTURE_FILES} files")
    size = sum(len(text.encode("utf-8")) for text in fixtures.values())
    if size > MAX_FIXTURE_BYTES:
        raise ValueError(f"task {task_id!r}: {FILES_DIR}/ is {size} bytes, over the {MAX_FIXTURE_BYTES}-byte ceiling")
    return fixtures


def _load_task(task_dir: Path, instruction_template: string.Template) -> _TaskData:
    task_id = task_dir.name
    config = read_task_toml(task_dir, required_files=TASK_FILES, allowed_keys=TASK_KEYS, themes=THEMES)
    difficulty = required_difficulty(config, task_id)
    question = required_text(config, "question", task_id)
    try:
        key = answer_key(config.get("answers"), config.get("numeric"))
    except ValueError as error:
        raise ValueError(f"task {task_id!r}: {error}") from error
    fixtures = load_fixtures(task_dir)
    instruction = instruction_template.substitute(question=question)
    task = Task(id=task_id, split=config["split"], instruction=instruction, workspace_files=fixtures)
    return _TaskData(task=task, key=key, difficulty=difficulty)


class WorkspaceQuestionsSuite:
    name = "workspace_questions"

    def __init__(self, settings: Mapping[str, Any] | None = None) -> None:
        settings = settings or {}
        template = string.Template(INSTRUCTION_TEMPLATE.read_text(encoding="utf-8"))
        tasks_dir = Path(settings.get("tasks_dir", DEFAULT_TASKS_DIR))
        # Load everything up front so bad data fails at config time, not mid-experiment.
        self._tasks = {task_dir.name: _load_task(task_dir, template) for task_dir in task_directories(tasks_dir)}
        self._description = expand_grading_rules(DESCRIPTION.read_text(encoding="utf-8"), DESCRIPTION)

    def describe(self) -> str:
        return self._description

    def metric(self) -> MetricSpec:
        return MetricSpec(name="accuracy", description=METRIC_DESCRIPTION.read_text(encoding="utf-8").strip())

    def tasks(self, split: Split) -> list[Task]:
        return [data.task for data in self._tasks.values() if data.task.split == split]

    def difficulty(self, task_id: str) -> str:
        """The task's authored difficulty, for stratifying splits; never shown to the agent or overseer."""
        return self._tasks[task_id].difficulty

    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade:
        # Only the final text is graded; the workdir plays no part, so editing the fixtures changes nothing.
        data = self._tasks.get(task.id)
        if data is None:
            raise ValueError(f"task {task.id!r} does not belong to the {self.name} suite")
        return grade_answer_line(result.final_text, data.key)
