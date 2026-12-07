"""Deal a suite's splits by the one procedure in hive/suites/split_dealing.py.

Usage:
    uv run python scripts/deal-suite-splits.py <suite> [--write] [--tasks-dir DIR]

<suite> is python_functions, bug_fix or workspace_questions. Without --write it prints the
split x difficulty table and the theme spread the procedure deals, and the tasks it would move;
the exit code is 1 if any task would move, so the dry run doubles as a check. With --write it
rewrites the `split = "..."` line of each moved task's task.toml and nothing else.

Deal again after adding, removing or relabelling a task (plan phase 2), and only before an
experiment's first held-out score: once a run has reported on held-out, its tasks must not move.
Exit code 0 means the splits are (now) the dealt ones, 1 that tasks would move or could not be
read, 2 a usage error.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from hive.suites.split_dealing import TARGET_SPLIT_SIZES, deal_splits, theme_spread_problems
from hive.suites.task_checks import CHECKED_SUITES, checks_module, default_tasks_dir, shipped_splits
from hive.suites.task_dirs import DIFFICULTIES, TASK_TOML

SPLIT_LINE = re.compile(r'^split = "[a-z]+"$', re.MULTILINE)


def _print_tables(labels, dealt) -> None:
    by_difficulty = Counter((dealt[task.id], task.difficulty) for task in labels)
    print(f"{'split':<12}" + "".join(f"{d:>8}" for d in DIFFICULTIES) + f"{'total':>8}")
    for split in TARGET_SPLIT_SIZES:
        row = [by_difficulty[(split, d)] for d in DIFFICULTIES]
        print(f"{split:<12}" + "".join(f"{n:>8}" for n in row) + f"{sum(row):>8}")
    by_theme = Counter((task.theme, dealt[task.id]) for task in labels)
    width = max(len(task.theme) for task in labels) + 2
    print(f"\n{'theme':<{width}}" + "".join(f"{s:>12}" for s in TARGET_SPLIT_SIZES))
    for theme in sorted({task.theme for task in labels}):
        print(f"{theme:<{width}}" + "".join(f"{by_theme[(theme, s)]:>12}" for s in TARGET_SPLIT_SIZES))
    for problem in theme_spread_problems(labels, dealt):
        print(f"note: {problem}")


def _with_split(toml: Path, split: str) -> str:
    """toml's text with only its split line changed."""
    text = toml.read_text(encoding="utf-8")
    if len(SPLIT_LINE.findall(text)) != 1:
        raise ValueError(f"{toml}: expected exactly one line `split = \"...\"`")
    return SPLIT_LINE.sub(f'split = "{split}"', text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Deal a suite's splits by the procedure in split_dealing.py.")
    parser.add_argument("suite", help=f"one of: {', '.join(sorted(CHECKED_SUITES))}")
    parser.add_argument("--write", action="store_true", help="rewrite the split line of every task that moves")
    parser.add_argument("--tasks-dir", type=Path, help="deal the tasks in this directory instead of the suite's own")
    args = parser.parse_args(argv)
    if args.suite not in CHECKED_SUITES:
        print(f"unknown suite {args.suite!r}; expected one of: {', '.join(sorted(CHECKED_SUITES))}", file=sys.stderr)
        return 2

    tasks_dir = args.tasks_dir or default_tasks_dir(args.suite)
    shipped, labels, problems = shipped_splits(args.suite, tasks_dir)
    if problems:
        print("cannot deal: some task labels could not be read")
        for problem in problems:
            print(f"      - {problem}")
        return 1
    try:
        dealt = deal_splits(labels, pinned_to_search=checks_module(args.suite).PINNED_TO_SEARCH)
    except ValueError as error:
        print(f"cannot deal: {error}")
        return 1

    _print_tables(labels, dealt)
    moves = sorted(task_id for task_id in dealt if shipped[task_id] != dealt[task_id])
    print(f"\n{len(moves)} tasks to move")
    for task_id in moves:
        print(f"      {task_id}: {shipped[task_id]} -> {dealt[task_id]}")
    if not moves:
        return 0
    if not args.write:
        print("rerun with --write to rewrite their task.toml split lines")
        return 1
    # Every new text is built before any file is written, so a bad file leaves the suite untouched.
    try:
        rewritten = {tasks_dir / task_id / TASK_TOML: _with_split(tasks_dir / task_id / TASK_TOML, dealt[task_id])
                     for task_id in moves}  # fmt: skip
    except ValueError as error:
        print(f"cannot write: {error}")
        return 1
    for toml, text in rewritten.items():
        toml.write_text(text, encoding="utf-8")
    print(f"wrote {len(moves)} task.toml split line(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
