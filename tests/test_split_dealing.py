"""The one split-dealing procedure every directory-per-task suite uses (hive/suites/split_dealing.py)."""

from __future__ import annotations

import random
from collections import Counter
from math import ceil, floor

import pytest

from hive.suites.split_dealing import (
    TARGET_SPLIT_SIZES,
    TaskLabels,
    deal_splits,
    difficulty_quotas,
    theme_spread_problems,
)
from hive.suites.task_dirs import DIFFICULTIES

TOTAL = sum(TARGET_SPLIT_SIZES.values())


def labelled_tasks(mix: dict[str, int], themes: tuple[str, ...] = ("alpha", "beta", "gamma", "delta", "epsilon")):
    """TOTAL tasks with the given difficulty mix, themes handed out round-robin so every theme has every difficulty."""
    tasks = []
    for difficulty, count in mix.items():
        for index in range(count):
            theme = themes[len(tasks) % len(themes)]
            tasks.append(TaskLabels(id=f"{difficulty}_{index:02d}", difficulty=difficulty, theme=theme))
    return tasks


def table(tasks: list[TaskLabels], splits: dict[str, str]) -> Counter[tuple[str, str]]:
    return Counter((splits[task.id], task.difficulty) for task in tasks)


# ---------------------------------------------------------------- quotas


def test_sizes_are_thirty_eight_and_twelve():
    assert TARGET_SPLIT_SIZES == {"search": 30, "validation": 8, "heldout": 12}


def test_quotas_for_fifteen_twenty_fifteen():
    quotas = difficulty_quotas({"easy": 15, "medium": 20, "hard": 15})
    as_rows = {split: [quotas[(split, d)] for d in DIFFICULTIES] for split in TARGET_SPLIT_SIZES}
    assert as_rows == {"search": [9, 12, 9], "validation": [2, 3, 3], "heldout": [4, 5, 3]}


def test_quotas_for_sixteen_twenty_fourteen():
    quotas = difficulty_quotas({"easy": 16, "medium": 20, "hard": 14})
    as_rows = {split: [quotas[(split, d)] for d in DIFFICULTIES] for split in TARGET_SPLIT_SIZES}
    assert as_rows == {"search": [10, 12, 8], "validation": [2, 3, 3], "heldout": [4, 5, 3]}


def test_quotas_hit_every_split_size_and_difficulty_total_with_each_cell_a_rounded_share():
    # Every difficulty mix of 50 tasks, so no mix phase 2 can produce is left untried.
    for easy in range(TOTAL + 1):
        for medium in range(TOTAL + 1 - easy):
            mix = {"easy": easy, "medium": medium, "hard": TOTAL - easy - medium}
            quotas = difficulty_quotas(mix)
            for split, size in TARGET_SPLIT_SIZES.items():
                assert sum(quotas[(split, d)] for d in DIFFICULTIES) == size, mix
            for difficulty, count in mix.items():
                assert sum(quotas[(s, difficulty)] for s in TARGET_SPLIT_SIZES) == count, mix
                for split, size in TARGET_SPLIT_SIZES.items():
                    share = size * count / TOTAL
                    assert floor(share) <= quotas[(split, difficulty)] <= ceil(share), (mix, split, difficulty)


def test_quotas_reject_a_total_other_than_the_split_sizes():
    with pytest.raises(ValueError, match="49"):
        difficulty_quotas({"easy": 15, "medium": 20, "hard": 14})


# ---------------------------------------------------------------- dealing


def test_deal_gives_exact_sizes_and_the_quota_of_every_difficulty():
    mix = {"easy": 16, "medium": 20, "hard": 14}
    tasks = labelled_tasks(mix)
    splits = deal_splits(tasks)
    assert Counter(splits.values()) == Counter(TARGET_SPLIT_SIZES)
    assert table(tasks, splits) == Counter({key: n for key, n in difficulty_quotas(mix).items() if n})


def test_deal_spreads_every_theme_within_a_rounded_share_of_each_split():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15}, themes=("a", "b", "c", "d", "e", "f", "g"))
    splits = deal_splits(tasks)
    assert theme_spread_problems(tasks, splits) == []


def test_deal_spreads_themes_that_are_bunched_by_id():
    # Ids sorted alphabetically put every "aaa" theme task first; dealing by id alone would pile it into search.
    tasks = [TaskLabels(f"{theme}_{d}_{i}", d, theme)
             for theme, n in (("aaa", 10), ("bbb", 10), ("ccc", 10), ("ddd", 10), ("eee", 10))
             for i, d in enumerate(DIFFICULTIES * 4) if i < n]  # fmt: skip
    assert len(tasks) == TOTAL
    assert theme_spread_problems(tasks, deal_splits(tasks)) == []


def test_deal_is_independent_of_input_order():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15})
    shuffled = list(tasks)
    random.Random(7).shuffle(shuffled)
    assert deal_splits(shuffled) == deal_splits(tasks)


def test_pinned_tasks_are_dealt_to_search():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15})
    unpinned = deal_splits(tasks)
    pinned = sorted(task_id for task_id, split in unpinned.items() if split != "search")[:4]
    splits = deal_splits(tasks, pinned_to_search=pinned)
    assert {splits[task_id] for task_id in pinned} == {"search"}
    assert Counter(splits.values()) == Counter(TARGET_SPLIT_SIZES)


def test_rejects_a_pinned_id_that_is_not_a_task():
    with pytest.raises(ValueError, match="no_such_task"):
        deal_splits(labelled_tasks({"easy": 15, "medium": 20, "hard": 15}), pinned_to_search=["no_such_task"])


def test_rejects_more_pinned_tasks_of_a_difficulty_than_search_holds():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15})
    hard = [task.id for task in tasks if task.difficulty == "hard"]
    with pytest.raises(ValueError, match="hard"):
        deal_splits(tasks, pinned_to_search=hard[:10])  # search holds 9 hard tasks


def test_rejects_the_wrong_number_of_tasks():
    with pytest.raises(ValueError, match="49"):
        deal_splits(labelled_tasks({"easy": 15, "medium": 20, "hard": 14}))


def test_rejects_an_unknown_difficulty_and_a_duplicate_id():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15})
    with pytest.raises(ValueError, match="brutal"):
        deal_splits(tasks[:-1] + [TaskLabels("odd_one", "brutal", "alpha")])
    with pytest.raises(ValueError, match="duplicate"):
        deal_splits(tasks[:-1] + [tasks[0]])


def test_theme_spread_problems_names_an_uneven_theme():
    tasks = labelled_tasks({"easy": 15, "medium": 20, "hard": 15})
    themed = {task.id: task for task in tasks}
    # Every "alpha" task in search: alpha holds 10 tasks, so search's even share is 6.
    splits = {task.id: ("search" if task.theme == "alpha" else "heldout") for task in themed.values()}
    problems = theme_spread_problems(tasks, splits)
    assert any("alpha" in problem and "search" in problem for problem in problems), problems
