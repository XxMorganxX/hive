"""The python_functions suite: implement one small function in solution.py, graded by hidden cases.

It exists to exercise the "code in a directory" task style through the universal Task
shape: the instruction plus a stub `solution.py` go to the agent, and the hidden cases
stay here. Grading copies solution.py into a fresh temporary directory and runs the
hidden cases against it in a separate process, or a separate no-network verifier
container on the docker backend. That verifier is shared with bug_fix and lives in
hive/suites/hidden_cases/, which documents its isolation.

Task data lives in tasks/<task-id>/ (AUTHORING.md is the full format):
    task.toml     id, split, difficulty, theme, function, description
    stub.py       signature + docstring; the body raises NotImplementedError
    cases.json    hidden: [{"args": [...], "kwargs": {...}, "expected": ...}, ...]
    reference.py  a correct solution, used only by tests for the P2 checks
"""

from __future__ import annotations

import string
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive.contracts import AgentResult, Grade, MetricSpec, Split, Task
from hive.sandbox.docker import DockerBackend
from hive.suites.hidden_cases import (
    CASES_FILE,
    DEFAULT_GRADE_TIMEOUT_S,
    RUNNER,
    VERIFIER_IMAGE,
    HiddenCases,
    HiddenCaseVerifier,
    grade_timeout_setting,
    load_cases,
)
from hive.suites.task_dirs import TASK_TOML, read_task_toml, required_text, task_directories

PACKAGE_DIR = Path(__file__).parent
DEFAULT_TASKS_DIR = PACKAGE_DIR / "tasks"
INSTRUCTION_TEMPLATE = PACKAGE_DIR / "instruction_template.md"
DESCRIPTION = PACKAGE_DIR / "DESCRIPTION.md"
METRIC_DESCRIPTION = PACKAGE_DIR / "metric_description.md"

SOLUTION_FILE = "solution.py"
STUB_FILE = "stub.py"
REFERENCE_FILE = "reference.py"
TASK_FILES = (TASK_TOML, STUB_FILE, CASES_FILE, REFERENCE_FILE)
TASK_KEYS = ("id", "split", "difficulty", "theme", "function", "description")
# What a task exercises; each task.toml names one. Used only to spread kinds of task across splits
# (hive/suites/split_dealing.py); AUTHORING.md says what each covers.
THEMES = ("text", "parsing", "escapes_patterns", "numbers_money", "dates_intervals", "nested_data", "graphs_grids",
          "rule_simulation")  # fmt: skip

# Re-exported: the verifier's runner, timeout default and image are part of this suite's grading.
__all__ = ["DEFAULT_GRADE_TIMEOUT_S", "RUNNER", "VERIFIER_IMAGE", "PythonFunctionsSuite"]


@dataclass(frozen=True)
class _TaskData:
    """Everything the suite knows about one task. Only `task` ever leaves the suite."""

    task: Task
    cases: HiddenCases
    difficulty: str | None


def _load_task(task_dir: Path, instruction_template: string.Template) -> _TaskData:
    task_id = task_dir.name
    config = read_task_toml(task_dir, required_files=TASK_FILES, allowed_keys=TASK_KEYS, themes=THEMES)
    function_name = config.get("function")
    if not isinstance(function_name, str) or not function_name.isidentifier():
        raise ValueError(f"task {task_id!r}: 'function' must be a Python identifier, got {function_name!r}")
    description = required_text(config, "description", task_id)

    cases_path = task_dir / CASES_FILE
    try:
        case_count = load_cases(cases_path)
    except ValueError as error:
        raise ValueError(f"task {task_id!r}: {error}") from error

    instruction = instruction_template.substitute(function_name=function_name, description=description)
    task = Task(
        id=task_id,
        split=config["split"],
        instruction=instruction,
        workspace_files={SOLUTION_FILE: (task_dir / STUB_FILE).read_text(encoding="utf-8")},
    )
    cases = HiddenCases(entry_file=SOLUTION_FILE, function_name=function_name, cases_path=cases_path,
                        case_count=case_count)  # fmt: skip
    return _TaskData(task=task, cases=cases, difficulty=config.get("difficulty"))


def _load_tasks(tasks_dir: Path) -> dict[str, _TaskData]:
    instruction_template = string.Template(INSTRUCTION_TEMPLATE.read_text(encoding="utf-8"))
    return {task_dir.name: _load_task(task_dir, instruction_template) for task_dir in task_directories(tasks_dir)}


class PythonFunctionsSuite:
    name = "python_functions"

    def __init__(self, settings: Mapping[str, Any] | None = None):
        settings = settings or {}
        self._verifier = HiddenCaseVerifier(
            timeout_s=grade_timeout_setting(settings),
            python_bin=str(settings.get("python_bin", sys.executable)),
            temp_prefix="hive-python-functions-",
        )
        self._tasks = _load_tasks(Path(settings.get("tasks_dir", DEFAULT_TASKS_DIR)))

    def use_sandbox(self, sandbox: DockerBackend) -> None:
        """Run every hidden-case check in its own no-network verifier container from now on."""
        self._verifier.use_sandbox(sandbox)

    def describe(self) -> str:
        return DESCRIPTION.read_text(encoding="utf-8")

    def metric(self) -> MetricSpec:
        return MetricSpec(
            name="mean_fraction_of_hidden_cases_passed",
            description=METRIC_DESCRIPTION.read_text(encoding="utf-8").strip(),
        )

    def tasks(self, split: Split) -> list[Task]:
        return [data.task for data in self._tasks.values() if data.task.split == split]

    def difficulty(self, task_id: str) -> str | None:
        """The task's authored difficulty, for stratifying splits; never shown to the agent or overseer."""
        return self._tasks[task_id].difficulty

    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade:
        # Only solution.py is graded; the agent's final text plays no part, so `result` is unused.
        data = self._tasks.get(task.id)
        if data is None:
            raise ValueError(f"task {task.id!r} does not belong to the {self.name} suite")
        return self._verifier.grade(Path(workdir), [SOLUTION_FILE], data.cases, load_label=SOLUTION_FILE)
