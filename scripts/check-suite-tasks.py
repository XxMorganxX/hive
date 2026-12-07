"""Check suite tasks before they ship: format, the P2 checks and grade-detail leaks.

Usage:
    uv run python scripts/check-suite-tasks.py <suite> [task-id ...] [--tasks-dir DIR] [--splits]

<suite> is python_functions, bug_fix or workspace_questions. With no task ids, every task in
the suite is checked. Each task is checked on its own (see hive/suites/task_checks.py, which
tests/test_suite_tasks.py also runs), so another author's half-written task never fails yours.
--splits also prints the split x difficulty table and checks that every task's split is the
one the procedure in hive/suites/split_dealing.py deals (scripts/deal-suite-splits.py applies
it). Exit code 0 means every check passed, 1 that something failed, 2 a usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from hive.suites.task_checks import (
    CHECKED_SUITES,
    TARGET_SPLIT_SIZES,
    check_task,
    default_tasks_dir,
    split_problems,
    split_table,
    task_ids,
)
from hive.suites.task_dirs import DIFFICULTIES


def _print_split_table(suite: str, tasks_dir: Path) -> None:
    counts, _ = split_table(suite, tasks_dir)
    print(f"\n{'split':<12}" + "".join(f"{d:>8}" for d in DIFFICULTIES) + f"{'total':>8}{'target':>8}")
    for split, target in TARGET_SPLIT_SIZES.items():
        row = [counts.get((split, d), 0) for d in DIFFICULTIES]
        print(f"{split:<12}" + "".join(f"{n:>8}" for n in row) + f"{sum(row):>8}{target:>8}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check suite tasks: format, P2 checks and grade-detail leaks.")
    parser.add_argument("suite", help=f"one of: {', '.join(sorted(CHECKED_SUITES))}")
    parser.add_argument("task_ids", nargs="*", help="task ids to check (default: every task in the suite)")
    parser.add_argument("--tasks-dir", type=Path, help="check tasks in this directory instead of the suite's own")
    parser.add_argument("--splits", action="store_true", help="also check that the splits are the dealt ones")
    args = parser.parse_args(argv)
    if args.suite not in CHECKED_SUITES:
        print(f"unknown suite {args.suite!r}; expected one of: {', '.join(sorted(CHECKED_SUITES))}", file=sys.stderr)
        return 2

    tasks_dir = args.tasks_dir or default_tasks_dir(args.suite)
    ids = args.task_ids or task_ids(args.suite, tasks_dir)
    if not ids:
        print(f"no tasks found in {tasks_dir}", file=sys.stderr)
        return 1

    failed = 0
    for task_id in ids:
        problems = check_task(args.suite, task_id, tasks_dir)
        if problems:
            failed += 1
            print(f"FAIL  {args.suite}/{task_id}")
            for problem in problems:
                print(f"      - {problem}")
        else:
            print(f"ok    {args.suite}/{task_id}")
    print(f"\n{len(ids) - failed} of {len(ids)} task(s) passed")

    split_failed = False
    if args.splits:
        _print_split_table(args.suite, tasks_dir)
        problems = split_problems(args.suite, tasks_dir)
        split_failed = bool(problems)
        print("\nsplits: " + ("final" if not problems else "not final"))
        for problem in problems:
            print(f"      - {problem}")
    return 1 if failed or split_failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
