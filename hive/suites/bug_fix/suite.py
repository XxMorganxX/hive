"""The bug_fix suite: a small Python module with a planted bug, a symptom in words, hidden cases.

Where python_functions asks the agent to write a function from a specification, bug_fix
hands it existing code that misbehaves and a description of the misbehaviour. The agent
has to read the code, find the cause and edit it, which leans on different harness habits
(reading before writing, reproducing the symptom, testing the fix).

Grading reuses the hidden-case verifier of python_functions (hive/suites/hidden_cases/):
every .py file the task shipped is copied out of the workdir into a fresh grading
directory, the entry module is imported there in a separate process (a separate
no-network container on the docker backend) and one function is called on the hidden
cases. The reward is the fraction that pass. Files the agent adds are not copied, so a fix
must live in the files the task shipped.

Task data lives in tasks/<task-id>/ (AUTHORING.md is the full format):
    task.toml   id, split, difficulty, theme, entry, function, symptom
    src/        the buggy code, written into the workdir at the same relative paths
    fix/        corrected copies of the files the fix changes; used only by tests (P2)
    cases.json  hidden: [{"args": [...], "kwargs": {...}, "expected": ...}, ...]
"""

from __future__ import annotations

import string
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from hive.contracts import AgentResult, Grade, MetricSpec, Split, Task
from hive.sandbox.docker import DockerBackend
from hive.suites.hidden_cases import CASES_FILE, HiddenCases, HiddenCaseVerifier, grade_timeout_setting, load_cases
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

SOURCE_DIR = "src"
FIX_DIR = "fix"
TASK_FILES = (TASK_TOML, SOURCE_DIR, FIX_DIR, CASES_FILE)
TASK_KEYS = ("id", "split", "difficulty", "theme", "entry", "function", "symptom")
# What kind of bug a task holds; each task.toml names one. Used only to spread kinds of task across
# splits (hive/suites/split_dealing.py); AUTHORING.md says what each covers.
THEMES = ("parsing", "output_encoding", "dates_times", "money_numbers", "shared_state", "ordering_boundaries")
# The load error names the code as a whole: the failing import may be any shipped module.
LOAD_LABEL = "the code"
# A task's code should be small enough to read; the cap keeps a stray data dump out of the workdir.
MAX_SOURCE_BYTES = 64_000


@dataclass(frozen=True)
class _TaskData:
    """Everything the suite knows about one task. Only `task` ever leaves the suite."""

    task: Task
    cases: HiddenCases
    graded_files: tuple[str, ...]
    difficulty: str


def _check_module_paths(sources: Mapping[str, str], entry: str, task_id: str) -> None:
    # The runner puts the entry's directory first on sys.path, so a module there or below it is
    # importable by its path relative to that directory, as well as by its path from src/.
    entry_dir = PurePosixPath(entry).parent
    for relative in sources:
        path = PurePosixPath(relative)
        if path.suffix != ".py":
            continue
        parts = [*path.parts[:-1], path.stem]
        if not all(part.isidentifier() for part in parts):
            raise ValueError(f"task {task_id!r}: {SOURCE_DIR}/{relative} is not an importable module path")
        top_level_names = {parts[0]}
        if path.is_relative_to(entry_dir) and entry_dir != PurePosixPath("."):
            top_level_names.add(PurePosixPath(*parts).relative_to(entry_dir).parts[0])
        # A module named like a stdlib one would shadow it for the code and the runner alike.
        for name in sorted(top_level_names & sys.stdlib_module_names):
            raise ValueError(f"task {task_id!r}: {SOURCE_DIR}/{relative} shadows the standard library module {name!r}")


def _load_task(task_dir: Path, instruction_template: string.Template) -> _TaskData:
    task_id = task_dir.name
    config = read_task_toml(task_dir, required_files=TASK_FILES, allowed_keys=TASK_KEYS, themes=THEMES)
    difficulty = required_difficulty(config, task_id)
    function_name = config.get("function")
    if not isinstance(function_name, str) or not function_name.isidentifier():
        raise ValueError(f"task {task_id!r}: 'function' must be a Python identifier, got {function_name!r}")
    symptom = required_text(config, "symptom", task_id)

    for directory in (SOURCE_DIR, FIX_DIR):
        if not (task_dir / directory).is_dir() or (task_dir / directory).is_symlink():
            raise ValueError(f"task {task_id!r}: {directory}/ must be a directory")
    sources = read_text_tree(task_dir / SOURCE_DIR, task_id)
    if not sources:
        raise ValueError(f"task {task_id!r}: {SOURCE_DIR}/ holds no files")
    if sum(len(text.encode("utf-8")) for text in sources.values()) > MAX_SOURCE_BYTES:
        raise ValueError(f"task {task_id!r}: {SOURCE_DIR}/ is over {MAX_SOURCE_BYTES} bytes")
    entry = config.get("entry")
    if not isinstance(entry, str) or not entry.endswith(".py") or entry not in sources:
        raise ValueError(f"task {task_id!r}: 'entry' must name a .py file in {SOURCE_DIR}/, got {entry!r}")
    _check_module_paths(sources, entry, task_id)

    cases_path = task_dir / CASES_FILE
    try:
        case_count = load_cases(cases_path)
    except ValueError as error:
        raise ValueError(f"task {task_id!r}: {error}") from error

    instruction = instruction_template.substitute(entry=entry, function_name=function_name, symptom=symptom)
    task = Task(id=task_id, split=config["split"], instruction=instruction, workspace_files=sources)
    cases = HiddenCases(entry_file=entry, function_name=function_name, cases_path=cases_path, case_count=case_count)
    graded = tuple(relative for relative in sources if relative.endswith(".py"))
    return _TaskData(task=task, cases=cases, graded_files=graded, difficulty=difficulty)


class BugFixSuite:
    name = "bug_fix"

    def __init__(self, settings: Mapping[str, Any] | None = None):
        settings = settings or {}
        self._verifier = HiddenCaseVerifier(
            timeout_s=grade_timeout_setting(settings),
            python_bin=str(settings.get("python_bin", sys.executable)),
            temp_prefix="hive-bug-fix-",
        )
        template = string.Template(INSTRUCTION_TEMPLATE.read_text(encoding="utf-8"))
        tasks_dir = Path(settings.get("tasks_dir", DEFAULT_TASKS_DIR))
        # Load everything up front so bad data fails at config time, not mid-experiment.
        self._tasks = {task_dir.name: _load_task(task_dir, template) for task_dir in task_directories(tasks_dir)}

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

    def difficulty(self, task_id: str) -> str:
        """The task's authored difficulty, for stratifying splits; never shown to the agent or overseer."""
        return self._tasks[task_id].difficulty

    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade:
        # Only the code is graded; the agent's final text plays no part, so `result` is unused.
        data = self._tasks.get(task.id)
        if data is None:
            raise ValueError(f"task {task.id!r} does not belong to the {self.name} suite")
        return self._verifier.grade(Path(workdir), data.graded_files, data.cases, load_label=LOAD_LABEL)
