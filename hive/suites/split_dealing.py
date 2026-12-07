"""Deal a suite's tasks into search, validation and held-out from their labels alone.

The one procedure every directory-per-task suite (python_functions, bug_fix, workspace_questions)
uses, run by `scripts/deal-suite-splits.py` and checked by `scripts/check-suite-tasks.py --splits`
and the tests. A task's labels are its id, difficulty and theme, all in its task.toml.

The procedure. Each (split, difficulty) cell's quota is split size x difficulty count / total,
rounded down, plus one for the cells with the largest remainders (ties: earlier difficulty, then
earlier split) until every split size and difficulty total is exact, skipping a cell that would
make that impossible. Each difficulty's tasks then fill its cells in the order search, validation,
held-out: pinned tasks first, the rest by id. Last, themes are evened out: while swapping two
unpinned tasks of the same difficulty in different splits can lower the theme imbalance (the sum,
over every theme and split, of the squared gap between the theme's tasks in the split and split
size x theme count / total), make the swap that lowers it most (ties: the pair whose ids sort
first). Swaps keep every split's difficulty counts, so the quotas stay exact, and the result
depends only on the labels and the pinned ids.

Why: stratifying by difficulty keeps the three splits equally hard, so a held-out score is
comparable with the search score it is reported next to (P7, P14); spreading themes means held-out
never tests a kind of task that search never showed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from fractions import Fraction
from itertools import combinations
from math import ceil, floor

from hive.contracts import Split
from hive.suites.task_dirs import DIFFICULTIES, TaskLabels

__all__ = ["PINNED_SPLIT", "TARGET_SPLIT_SIZES", "TARGET_TOTAL", "TaskLabels", "deal_splits", "difficulty_quotas",
           "theme_spread_problems"]  # fmt: skip

# The final size of every directory-per-task suite's splits (tasks/eval-sets-and-first-climb.md).
TARGET_SPLIT_SIZES: dict[Split, int] = {"search": 30, "validation": 8, "heldout": 12}
TARGET_TOTAL = sum(TARGET_SPLIT_SIZES.values())
# Tasks a suite pins here (its checks.py PINNED_TO_SEARCH) are always dealt to this split.
PINNED_SPLIT: Split = "search"

Cell = tuple[Split, str]  # (split, difficulty)


def difficulty_quotas(difficulty_counts: Mapping[str, int]) -> dict[Cell, int]:
    """(split, difficulty) -> how many tasks of that difficulty the split holds, by largest remainder."""
    unknown = sorted(set(difficulty_counts) - set(DIFFICULTIES))
    if unknown:
        raise ValueError(f"unknown difficulty {', '.join(map(repr, unknown))}; expected one of {DIFFICULTIES}")
    counts = {difficulty: difficulty_counts.get(difficulty, 0) for difficulty in DIFFICULTIES}
    total = sum(counts.values())
    if total != TARGET_TOTAL:
        raise ValueError(f"the suite has {total} tasks; the splits {TARGET_SPLIT_SIZES} need exactly {TARGET_TOTAL}")
    splits = list(TARGET_SPLIT_SIZES)
    share = {(s, d): Fraction(TARGET_SPLIT_SIZES[s] * counts[d], total) for s in splits for d in DIFFICULTIES}
    quotas = {cell: floor(value) for cell, value in share.items()}
    # Only a cell with a remainder may be rounded up; take them largest remainder first.
    candidates = sorted(
        (cell for cell in share if share[cell] > quotas[cell]),
        key=lambda cell: (-(share[cell] - quotas[cell]), DIFFICULTIES.index(cell[1]), splits.index(cell[0])),
    )

    def missing(quotas: dict[Cell, int]) -> tuple[dict[Split, int], dict[str, int]]:
        rows = {s: TARGET_SPLIT_SIZES[s] - sum(quotas[(s, d)] for d in DIFFICULTIES) for s in splits}
        columns = {d: counts[d] - sum(quotas[(s, d)] for s in splits) for d in DIFFICULTIES}
        return rows, columns

    def round_up(index: int, quotas: dict[Cell, int]) -> dict[Cell, int] | None:
        """The first completion, in candidate order, that hits every row and column; None if there is none."""
        rows, columns = missing(quotas)
        if all(n == 0 for n in rows.values()) and all(n == 0 for n in columns.values()):
            return quotas
        if index == len(candidates):
            return None
        split, difficulty = candidates[index]
        if rows[split] > 0 and columns[difficulty] > 0:
            taken = round_up(index + 1, {**quotas, (split, difficulty): quotas[(split, difficulty)] + 1})
            if taken is not None:
                return taken
        return round_up(index + 1, quotas)

    result = round_up(0, quotas)
    # Rounding every share down leaves each row and column short by the sum of its remainders, which
    # a choice of round-ups always covers (each cell is floor or ceil of a share); this is a guard.
    if result is None:
        raise AssertionError(f"no largest-remainder rounding of {counts} over {TARGET_SPLIT_SIZES}")
    return result


def deal_splits(tasks: Iterable[TaskLabels], pinned_to_search: Iterable[str] = ()) -> dict[str, Split]:
    """Task id -> split, by the procedure in this module's docstring."""
    tasks = sorted(tasks, key=lambda task: task.id)
    ids = [task.id for task in tasks]
    duplicates = sorted(task_id for task_id, n in Counter(ids).items() if n > 1)
    if duplicates:
        raise ValueError(f"duplicate task id(s) {', '.join(duplicates)}")
    quotas = difficulty_quotas(Counter(task.difficulty for task in tasks))
    pinned = set(pinned_to_search)
    unknown = sorted(pinned - set(ids))
    if unknown:
        raise ValueError(f"pinned task id(s) {', '.join(unknown)} are not tasks of this suite")

    splits: dict[str, Split] = {}
    for difficulty in DIFFICULTIES:
        of_difficulty = [task for task in tasks if task.difficulty == difficulty]
        pinned_here = sum(task.id in pinned for task in of_difficulty)
        if pinned_here > quotas[(PINNED_SPLIT, difficulty)]:
            raise ValueError(
                f"{pinned_here} {difficulty} tasks are pinned to {PINNED_SPLIT}, which holds only "
                f"{quotas[(PINNED_SPLIT, difficulty)]} {difficulty} tasks"
            )
        slots = [split for split in TARGET_SPLIT_SIZES for _ in range(quotas[(split, difficulty)])]
        ordered = sorted(of_difficulty, key=lambda task: (task.id not in pinned, task.id))
        splits.update((task.id, split) for task, split in zip(ordered, slots, strict=True))

    _even_out_themes(tasks, splits, pinned)
    return splits


def _even_out_themes(tasks: list[TaskLabels], splits: dict[str, Split], pinned: set[str]) -> None:
    """Make the best imbalance-lowering swap until none lowers it (tasks are sorted by id)."""
    theme_totals = Counter(task.theme for task in tasks)
    share = {
        (theme, split): Fraction(size * count, len(tasks))
        for theme, count in theme_totals.items()
        for split, size in TARGET_SPLIT_SIZES.items()
    }
    counts = Counter((task.theme, splits[task.id]) for task in tasks)
    swappable = [task for task in tasks if task.id not in pinned]

    def gain(a: TaskLabels, b: TaskLabels) -> Fraction:
        split_a, split_b = splits[a.id], splits[b.id]
        cells = ((a.theme, split_a), (a.theme, split_b), (b.theme, split_a), (b.theme, split_b))
        before = sum((counts[cell] - share[cell]) ** 2 for cell in cells)
        after_counts = {cell: counts[cell] for cell in cells}
        after_counts[(a.theme, split_a)] -= 1
        after_counts[(a.theme, split_b)] += 1
        after_counts[(b.theme, split_b)] -= 1
        after_counts[(b.theme, split_a)] += 1
        return before - sum((after_counts[cell] - share[cell]) ** 2 for cell in cells)

    while True:
        best: tuple[Fraction, TaskLabels, TaskLabels] | None = None
        for a, b in combinations(swappable, 2):
            if a.difficulty != b.difficulty or a.theme == b.theme or splits[a.id] == splits[b.id]:
                continue
            lowered = gain(a, b)
            if lowered > 0 and (best is None or lowered > best[0]):
                best = (lowered, a, b)
        if best is None:
            return
        _, a, b = best
        split_a, split_b = splits[a.id], splits[b.id]
        counts[(a.theme, split_a)] -= 1
        counts[(a.theme, split_b)] += 1
        counts[(b.theme, split_b)] -= 1
        counts[(b.theme, split_a)] += 1
        splits[a.id], splits[b.id] = split_b, split_a


def theme_spread_problems(tasks: Iterable[TaskLabels], splits: Mapping[str, str]) -> list[str]:
    """Themes whose count in some split is not its share (split size x theme count / total) rounded either way."""
    tasks = list(tasks)
    theme_totals = Counter(task.theme for task in tasks)
    counts = Counter((task.theme, splits[task.id]) for task in tasks)
    problems = []
    for theme in sorted(theme_totals):
        for split, size in TARGET_SPLIT_SIZES.items():
            share = Fraction(size * theme_totals[theme], len(tasks))
            low, high = floor(share), ceil(share)
            if not low <= counts[(theme, split)] <= high:
                problems.append(
                    f"theme {theme!r} has {counts[(theme, split)]} task(s) in {split!r}; an even spread puts "
                    f"{low}{'' if low == high else f' or {high}'} there ({theme_totals[theme]} {theme} tasks in all)"
                )
    return problems
