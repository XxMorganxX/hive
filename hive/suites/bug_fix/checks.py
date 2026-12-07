"""P2 and leak checks for one bug_fix task; run through hive/suites/task_checks.py."""

from __future__ import annotations

from pathlib import Path

from hive.contracts import Task
from hive.suites.bug_fix.suite import DEFAULT_TASKS_DIR, FIX_DIR, SOURCE_DIR, TASK_FILES, THEMES, BugFixSuite
from hive.suites.hidden_cases import CASES_FILE
from hive.suites.task_checks import case_values, grade_files, hidden_strings, leak_problems
from hive.suites.task_dirs import read_text_tree

SUITE_CLASS = BugFixSuite
__all__ = ["DEFAULT_TASKS_DIR", "PINNED_TO_SEARCH", "SUITE_CLASS", "TASK_FILES", "THEMES", "check"]

# Always dealt to search (hive/suites/split_dealing.py): the scripted dry-run seed in
# harnesses/scripted-bug-fix/ names these tasks, and a seed that named a validation or
# held-out task would show it to the overseer (P7). tests/test_experiments.py checks the seed
# names no others.
PINNED_TO_SEARCH = ("sales_summary", "expression_evaluator")


def check(suite: BugFixSuite, task: Task, task_dir: Path, scratch: Path) -> list[str]:
    problems = []
    secrets = hidden_strings(case_values(task_dir / CASES_FILE))
    sources = dict(task.workspace_files)
    try:
        fixes = read_text_tree(task_dir / FIX_DIR, task.id)
    except ValueError as error:
        return [f"format: {error}"]
    if not fixes:
        problems.append(f"format: {FIX_DIR}/ is empty; it must hold the corrected copy of every file the fix changes")
    for relative, text in sorted(fixes.items()):
        if relative not in sources:
            problems.append(f"format: {FIX_DIR}/{relative} has no counterpart in {SOURCE_DIR}/; a fix edits shipped files only")
        elif text == sources[relative]:
            problems.append(f"format: {FIX_DIR}/{relative} is identical to {SOURCE_DIR}/{relative}")

    graded = grade_files(suite, task, sources, scratch / "buggy")
    if graded.reward >= 1.0:
        problems.append(f"P2: the shipped code must fail at least one hidden case, but it passes all ({graded.detail})")
    problems.extend(leak_problems("the shipped code", graded, secrets))

    graded = grade_files(suite, task, {**sources, **fixes}, scratch / "fixed")
    if graded.reward != 1.0:
        problems.append(f"P2: {SOURCE_DIR}/ with {FIX_DIR}/ applied must score 1.0, got {graded.reward:.3f} "
                        f"({graded.detail})")  # fmt: skip
    problems.extend(leak_problems("the reference fix", graded, secrets))
    return problems
