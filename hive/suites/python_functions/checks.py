"""P2 and leak checks for one python_functions task; run through hive/suites/task_checks.py."""

from __future__ import annotations

from pathlib import Path

from hive.contracts import Task
from hive.suites.hidden_cases import CASES_FILE
from hive.suites.python_functions.suite import (
    DEFAULT_TASKS_DIR,
    REFERENCE_FILE,
    SOLUTION_FILE,
    STUB_FILE,
    TASK_FILES,
    THEMES,
    PythonFunctionsSuite,
)
from hive.suites.task_checks import case_values, grade_files, hidden_strings, leak_problems

SUITE_CLASS = PythonFunctionsSuite
__all__ = ["DEFAULT_TASKS_DIR", "PINNED_TO_SEARCH", "SUITE_CLASS", "TASK_FILES", "THEMES", "check"]

# Always dealt to search (hive/suites/split_dealing.py): the scripted dry-run seed in
# harnesses/scripted-python-functions/ names these tasks, and a seed that named a validation or
# held-out task would show it to the overseer (P7). tests/test_experiments.py checks the seed
# names no others.
PINNED_TO_SEARCH = ("roman_to_int", "slugify", "day_of_year", "run_length_encode")


def check(suite: PythonFunctionsSuite, task: Task, task_dir: Path, scratch: Path) -> list[str]:
    problems = []
    secrets = hidden_strings(case_values(task_dir / CASES_FILE))

    reference = (task_dir / REFERENCE_FILE).read_text(encoding="utf-8")
    graded = grade_files(suite, task, {SOLUTION_FILE: reference}, scratch / "reference")
    if graded.reward != 1.0:
        problems.append(f"P2: {REFERENCE_FILE} must score 1.0, got {graded.reward:.3f} ({graded.detail})")
    problems.extend(leak_problems(REFERENCE_FILE, graded, secrets))

    stub = (task_dir / STUB_FILE).read_text(encoding="utf-8")
    graded = grade_files(suite, task, {SOLUTION_FILE: stub}, scratch / "stub")
    if graded.reward != 0.0 or "NotImplementedError" not in graded.detail:
        problems.append(f"P2: {STUB_FILE} must score 0 by raising NotImplementedError, got {graded.reward:.3f} "
                        f"({graded.detail})")  # fmt: skip
    problems.extend(leak_problems(STUB_FILE, graded, secrets))
    return problems
