"""The exact_answer suite: short questions graded by normalized exact match.

It is the smallest suite that still exercises the whole loop: no workspace files,
no subprocesses, a binary reward. Reference answers stay inside this module; a
`Task` carries only the rendered instruction, and grader feedback reports what
the agent said, never what was expected, because the overseer reads it (P2, P10).

The overseer-facing text (DESCRIPTION.md, whose "Metric" section is also the
metric description) and the agent-facing instruction template live in files
next to this module, so each has exactly one source. The answer-line parsing,
normalization and comparison, and the rules text DESCRIPTION.md pulls in, are
shared with workspace_questions in hive/suites/answer_matching.py.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from hive.contracts import SPLITS, AgentResult, Grade, MetricSpec, Split, Task
from hive.suites.answer_matching import (
    AnswerKey,
    answer_key,
    expand_grading_rules,
    extract_answer,
    grade_answer_line,
    normalize_answer,
    parse_number,
)

_HERE = Path(__file__).resolve().parent
BUNDLED_TASKS_FILE = _HERE / "tasks.jsonl"
DESCRIPTION_FILE = _HERE / "DESCRIPTION.md"
INSTRUCTION_TEMPLATE_FILE = _HERE / "instruction_template.md"

QUESTION_PLACEHOLDER = "{question}"
METRIC_HEADING = "## Metric"

_ROW_FIELDS = {"id", "split", "question", "answers", "numeric"}

# Parsing and normalization are shared with workspace_questions (hive/suites/answer_matching.py);
# re-exported here because they are this suite's grading rules too.
__all__ = ["ExactAnswerSuite", "extract_answer", "normalize_answer", "parse_number"]


def _load_rows(path: Path) -> list[tuple[int, dict[str, Any]]]:
    rows = []
    for line_number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: invalid JSON: {error}") from error
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{line_number}: each line must be a JSON object")
        rows.append((line_number, row))
    if not rows:
        raise ValueError(f"{path}: no tasks found")
    return rows


def _validate_row(row: dict[str, Any], where: str, seen_ids: set[str]) -> AnswerKey:
    missing = sorted(_ROW_FIELDS - row.keys())
    if missing:
        raise ValueError(f"{where}: missing field(s) {', '.join(missing)}")
    unknown = sorted(row.keys() - _ROW_FIELDS)
    if unknown:
        raise ValueError(f"{where}: unknown field(s) {', '.join(unknown)}")
    task_id = row["id"]
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError(f"{where}: 'id' must be a non-empty string")
    if task_id in seen_ids:
        raise ValueError(f"{where}: duplicate id {task_id!r}")
    if row["split"] not in SPLITS:
        raise ValueError(f"{where}: 'split' must be one of {SPLITS}, got {row['split']!r}")
    if not isinstance(row["question"], str) or not row["question"].strip():
        raise ValueError(f"{where}: 'question' must be a non-empty string")
    try:
        return answer_key(row["answers"], row["numeric"])
    except ValueError as error:
        raise ValueError(f"{where}: {error}") from error


def _metric_section(description: str) -> str:
    """The body of DESCRIPTION.md's metric section, so the metric text has one source."""
    lines = description.splitlines()
    try:
        start = lines.index(METRIC_HEADING) + 1
    except ValueError as error:
        raise ValueError(f"{DESCRIPTION_FILE} has no '{METRIC_HEADING}' section") from error
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    section = "\n".join(lines[start:end]).strip()
    if not section:
        raise ValueError(f"{DESCRIPTION_FILE}: '{METRIC_HEADING}' section is empty")
    return section


class ExactAnswerSuite:
    name = "exact_answer"

    def __init__(self, settings: Mapping[str, Any] | None = None) -> None:
        settings = settings or {}
        tasks_file = Path(settings.get("tasks_file", BUNDLED_TASKS_FILE))
        template = INSTRUCTION_TEMPLATE_FILE.read_text()
        if template.count(QUESTION_PLACEHOLDER) != 1:
            raise ValueError(f"{INSTRUCTION_TEMPLATE_FILE} must contain {QUESTION_PLACEHOLDER} exactly once")
        self._description = expand_grading_rules(DESCRIPTION_FILE.read_text(), DESCRIPTION_FILE)
        self._metric = MetricSpec(name="accuracy", description=_metric_section(self._description))

        # Load everything up front so bad data fails at config time, not mid-experiment.
        self._tasks: dict[str, Task] = {}
        self._answer_keys: dict[str, AnswerKey] = {}
        for line_number, row in _load_rows(tasks_file):
            key = _validate_row(row, f"{tasks_file}:{line_number}", set(self._tasks))
            # str.replace, not str.format, so braces inside a question are never interpreted.
            instruction = template.replace(QUESTION_PLACEHOLDER, row["question"].strip())
            self._tasks[row["id"]] = Task(id=row["id"], split=row["split"], instruction=instruction)
            self._answer_keys[row["id"]] = key

    def describe(self) -> str:
        return self._description

    def metric(self) -> MetricSpec:
        return self._metric

    def tasks(self, split: Split) -> list[Task]:
        if split not in SPLITS:
            raise ValueError(f"unknown split {split!r}; expected one of {SPLITS}")
        return [task for task in self._tasks.values() if task.split == split]

    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade:
        key = self._answer_keys.get(task.id)
        if key is None:
            raise ValueError(f"task {task.id!r} is not part of the {self.name} suite")
        return grade_answer_line(result.final_text, key)
