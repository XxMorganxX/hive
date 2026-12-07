"""Authoring checks for one task of a directory-per-task suite: format, P2 and leak checks.

`scripts/check-suite-tasks.py` and `tests/test_suite_tasks.py` both call `check_task`, so the
command an author runs and the test suite can never disagree about what makes a task valid.

A task is checked on its own: its directory is copied into an empty tasks directory and the
suite is built from that, so one author's half-written task never fails another author's
check. Each suite's own P2 checks live in its `checks.py` (python_functions, bug_fix,
workspace_questions) and run through the suite's real `grade`, on the host backend.

The P2 checks (docs/FOUNDING_PRINCIPLES.md) are: the reference solution scores exactly 1.0,
and doing nothing does not. For python_functions the untouched stub scores 0; for bug_fix the
shipped buggy code scores strictly below 1.0 (it usually passes some cases, by design); for
workspace_questions a wrong answer and a missing answer line score 0. Every grade detail the
checks produce is also searched for hidden values: the grader must never reveal them.
"""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from hive.contracts import SPLITS, AgentResult, Grade, Split, Task, Usage
from hive.suites.split_dealing import TARGET_SPLIT_SIZES, TARGET_TOTAL, deal_splits, difficulty_quotas
from hive.suites.task_dirs import DIFFICULTIES, IGNORED_NAMES, TASK_TOML, TaskLabels, read_task_labels

# Suite name -> the module holding its SUITE_CLASS, DEFAULT_TASKS_DIR, TASK_FILES, THEMES,
# PINNED_TO_SEARCH and check(...).
CHECKED_SUITES: dict[str, str] = {
    "python_functions": "hive.suites.python_functions.checks",
    "bug_fix": "hive.suites.bug_fix.checks",
    "workspace_questions": "hive.suites.workspace_questions.checks",
}
# Hidden values shorter than this are not searched for in grade details: "1" or "ab" would
# match the grader's own wording ("passed 1/8") and say nothing about a leak.
MIN_LEAK_CHECK_CHARS = 3
# The fixed words the graders' details are built from; a hidden value that is part of this text
# (an input such as "passed" or "answer") is not evidence of a leak when it shows up.
GRADER_VOCABULARY = (
    "passed hidden cases; failures: wrong answer. grading timed out. grading runner exited without a result "
    "(exit code). failed to load: function not defined. solution could not be loaded. the code. not found. "
    "is a symbolic link; only regular files in the working directory are graded. could not read. "
    "is larger than bytes. unnamed exception. other. "
    "the code under test wrote more than bytes to the grading runner's result stream. "
    'parsed answer "": correct incorrect. no "answer:" line found. notimplementederror'
)


def checks_module(suite_name: str) -> ModuleType:
    if suite_name not in CHECKED_SUITES:
        raise ValueError(f"unknown suite {suite_name!r}; checked suites: {', '.join(sorted(CHECKED_SUITES))}")
    return importlib.import_module(CHECKED_SUITES[suite_name])


def default_tasks_dir(suite_name: str) -> Path:
    return Path(checks_module(suite_name).DEFAULT_TASKS_DIR)


def task_ids(suite_name: str, tasks_dir: Path | None = None) -> list[str]:
    """Every task directory's name in the suite, sorted, without loading any task."""
    root = Path(tasks_dir) if tasks_dir is not None else default_tasks_dir(suite_name)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))


def check_task(suite_name: str, task_id: str, tasks_dir: Path | None = None) -> list[str]:
    """Every problem with one task, as messages an author can act on; [] means the task is valid."""
    module = checks_module(suite_name)
    root = Path(tasks_dir) if tasks_dir is not None else Path(module.DEFAULT_TASKS_DIR)
    source = root / task_id
    if not source.is_dir():
        return [f"no task directory {source}"]
    # The format is exact: a stray generator script or draft beside the task files is a mistake.
    extras = sorted(p.name for p in source.iterdir() if p.name not in module.TASK_FILES and p.name not in IGNORED_NAMES)
    if extras:
        return [f"format: unexpected entries in the task directory: {', '.join(extras)} "
                f"(a task holds exactly {', '.join(module.TASK_FILES)})"]  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="hive-task-check-") as scratch:
        isolated_tasks = Path(scratch) / "tasks"
        task_dir = isolated_tasks / task_id
        # symlinks=True copies links as links, so the loader sees (and refuses) them as the real one would.
        shutil.copytree(source, task_dir, symlinks=True, ignore=shutil.ignore_patterns(*IGNORED_NAMES, "*.pyc"))
        try:
            suite = module.SUITE_CLASS({"tasks_dir": str(isolated_tasks)})
        except ValueError as error:
            return [f"format: {error}"]
        task = next(task for split in SPLITS for task in suite.tasks(split))
        problems = []
        if suite.difficulty(task_id) is None:
            problems.append(f"format: task.toml needs a difficulty, one of {DIFFICULTIES}")
        problems.extend(module.check(suite, task, task_dir, Path(scratch) / "work"))
        return problems


# ---------------------------------------------------------------- helpers for the suites' checks


def grade_files(suite: Any, task: Task, files: Mapping[str, str], workdir: Path, final_text: str = "done") -> Grade:
    """Grade `files` as the agent's finished workdir, through the suite's real grade path."""
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    for relative, text in files.items():
        target = workdir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    result = AgentResult(status="completed", final_text=final_text, usage=Usage(), wall_clock_s=0.0)
    return suite.grade(task, result, workdir)


def hidden_strings(values: Iterable[Any]) -> set[str]:
    """Text forms of hidden values (and of every element inside them) long enough to search for."""
    found: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, str):
            found.add(value)
        elif isinstance(value, (list, dict)) or (isinstance(value, (int, float)) and not isinstance(value, bool)):
            found.add(json.dumps(value, ensure_ascii=False))
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                visit(key)
                visit(item)

    for value in values:
        visit(value)
    return {text for text in found if len(text.strip()) >= MIN_LEAK_CHECK_CHARS}


def case_values(cases_path: Path) -> list[Any]:
    """Every input and expected value in a cases.json: all of it is hidden from the agent."""
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    values: list[Any] = []
    for case in cases:
        values.extend(case.get("args", []))
        values.extend(case.get("kwargs", {}).values())
        values.append(case["expected"])
    return values


def leak_problems(label: str, grade: Grade, secrets: Iterable[str]) -> list[str]:
    detail = grade.detail.lower()
    leaked = sorted(
        secret for secret in secrets if secret.lower() in detail and secret.lower() not in GRADER_VOCABULARY
    )
    if not leaked:
        return []
    shown = ", ".join(repr(secret[:40]) for secret in leaked[:3])
    return [f"leak: the grade detail for {label} reveals hidden value(s) {shown}: {grade.detail!r}"]


def read_task_config(task_dir: Path) -> dict[str, Any]:
    return tomllib.loads((task_dir / TASK_TOML).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- final splits


def shipped_splits(
    suite_name: str, tasks_dir: Path | None = None
) -> tuple[dict[str, Split], list[TaskLabels], list[str]]:
    """(task id -> the split its task.toml names, every task's labels, unreadable tasks).

    Only the keys dealing needs are read (hive/suites/task_dirs.read_task_labels), so a task
    with a broken fixture still shows up in the split table.
    """
    root = Path(tasks_dir) if tasks_dir is not None else default_tasks_dir(suite_name)
    themes = checks_module(suite_name).THEMES
    splits: dict[str, Split] = {}
    labels: list[TaskLabels] = []
    problems = []
    for task_id in task_ids(suite_name, root):
        try:
            split, task_labels = read_task_labels(root / task_id, themes=themes)
        except ValueError as error:
            problems.append(str(error))
            continue
        splits[task_id] = split
        labels.append(task_labels)
    return splits, labels, problems


def split_table(suite_name: str, tasks_dir: Path | None = None) -> tuple[dict[tuple[str, str], int], list[str]]:
    """(split, difficulty) -> task count as shipped, plus the tasks whose labels could not be read."""
    splits, labels, problems = shipped_splits(suite_name, tasks_dir)
    return dict(Counter((splits[task.id], task.difficulty) for task in labels)), problems


def split_problems(
    suite_name: str, tasks_dir: Path | None = None, pinned_to_search: Iterable[str] | None = None
) -> list[str]:
    """Why the shipped splits are not final: wrong sizes, or not the splits the procedure deals.

    The procedure is hive/suites/split_dealing.py; `scripts/deal-suite-splits.py <suite> --write`
    applies it. pinned_to_search defaults to the suite's PINNED_TO_SEARCH.
    """
    splits, labels, problems = shipped_splits(suite_name, tasks_dir)
    if problems:
        return problems
    sizes = Counter(splits.values())
    for split, size in TARGET_SPLIT_SIZES.items():
        if sizes[split] != size:
            problems.append(f"split {split!r} has {sizes[split]} tasks; the target is {size}")
    if len(labels) != TARGET_TOTAL:
        return problems
    quotas = difficulty_quotas(Counter(task.difficulty for task in labels))
    counts = Counter((splits[task.id], task.difficulty) for task in labels)
    for split in TARGET_SPLIT_SIZES:
        for difficulty in DIFFICULTIES:
            if counts[(split, difficulty)] != quotas[(split, difficulty)]:
                problems.append(
                    f"split {split!r} has {counts[(split, difficulty)]} {difficulty} task(s); "
                    f"its quota is {quotas[(split, difficulty)]}"
                )
    if pinned_to_search is None:
        pinned_to_search = checks_module(suite_name).PINNED_TO_SEARCH
    try:
        dealt = deal_splits(labels, pinned_to_search=pinned_to_search)
    except ValueError as error:
        return [*problems, f"the splits cannot be dealt: {error}"]
    problems.extend(
        f"{task.id} is in {splits[task.id]!r}; the deal puts it in {dealt[task.id]!r}"
        for task in labels
        if splits[task.id] != dealt[task.id]
    )
    if problems:
        problems.append(f"run `uv run python scripts/deal-suite-splits.py {suite_name} --write` to deal them again")
    return problems
