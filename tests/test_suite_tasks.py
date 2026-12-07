"""Every task of every directory-per-task suite passes the authoring checks, and the splits reach their target.

The checks are hive/suites/task_checks.check_task, the same function scripts/check-suite-tasks.py
runs, parametrized by task id so a failure names the task.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hive.contracts import Grade
from hive.suites.split_dealing import TaskLabels, deal_splits, theme_spread_problems
from hive.suites.task_checks import (
    CHECKED_SUITES,
    MIN_LEAK_CHECK_CHARS,
    TARGET_SPLIT_SIZES,
    check_task,
    checks_module,
    default_tasks_dir,
    hidden_strings,
    leak_problems,
    shipped_splits,
    split_problems,
    task_ids,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "check-suite-tasks.py"
DEAL_SCRIPT = REPO_ROOT / "scripts" / "deal-suite-splits.py"
ALL_TASKS = [(suite, task_id) for suite in sorted(CHECKED_SUITES) for task_id in task_ids(suite)]


@pytest.mark.parametrize(("suite_name", "task_id"), ALL_TASKS, ids=[f"{s}/{t}" for s, t in ALL_TASKS])
def test_task_passes_the_authoring_checks(suite_name, task_id):
    assert check_task(suite_name, task_id) == []


def test_every_checked_suite_ships_tasks():
    for suite_name in CHECKED_SUITES:
        assert task_ids(suite_name), suite_name


# ---------------------------------------------------------------- final splits

TARGET_TOTAL = sum(TARGET_SPLIT_SIZES.values())


def _final_split_param(suite_name: str):
    # While authoring is in progress (fewer than the target number of tasks) the final-state
    # test is an expected failure that shows as "x" in every run. Once the suite has its full
    # count it is enforced, so it can't stay unmet without failing the build. strict=True makes
    # an unexpected pass fail too, so the marker can't outlive its reason.
    count = len(task_ids(suite_name))
    still_authoring = count < TARGET_TOTAL
    mark = pytest.mark.xfail(still_authoring, strict=True,
                             reason=f"authoring in progress: {count} of {TARGET_TOTAL} tasks")  # fmt: skip
    return pytest.param(suite_name, marks=mark, id=suite_name)


@pytest.mark.parametrize("suite_name", [_final_split_param(name) for name in sorted(CHECKED_SUITES)])
def test_suite_has_its_final_stratified_splits(suite_name):
    assert split_problems(suite_name) == []


@pytest.mark.parametrize("suite_name", sorted(CHECKED_SUITES))
def test_shipped_splits_are_the_ones_the_procedure_deals(suite_name):
    # Guards against moving a task by hand: a relabel or a new task means rerunning
    # scripts/deal-suite-splits.py <suite> --write, which this then agrees with.
    shipped, labels, problems = shipped_splits(suite_name)
    assert problems == []
    dealt = deal_splits(labels, pinned_to_search=checks_module(suite_name).PINNED_TO_SEARCH)
    moved = {task_id: (shipped[task_id], dealt[task_id]) for task_id in shipped if shipped[task_id] != dealt[task_id]}
    assert moved == {}, "task -> (split in task.toml, split the procedure deals)"


@pytest.mark.parametrize("suite_name", sorted(CHECKED_SUITES))
def test_shipped_splits_spread_every_theme_evenly(suite_name):
    shipped, labels, _ = shipped_splits(suite_name)
    assert theme_spread_problems(labels, shipped) == []


@pytest.mark.parametrize("suite_name", sorted(CHECKED_SUITES))
def test_pinned_tasks_exist_and_ship_in_search(suite_name):
    shipped, _, _ = shipped_splits(suite_name)
    assert {shipped.get(task_id) for task_id in checks_module(suite_name).PINNED_TO_SEARCH} == {"search"}


THEMES = ("parsing", "shared_state", "money_numbers", "dates_times", "output_encoding")  # bug_fix themes


def write_toml_only_task(tasks_dir: Path, task_id: str, split: str, difficulty: str, theme: str = "parsing") -> None:
    (tasks_dir / task_id).mkdir(parents=True)
    (tasks_dir / task_id / "task.toml").write_text(
        f'id = "{task_id}"\nsplit = "{split}"\ndifficulty = "{difficulty}"\ntheme = "{theme}"\n'
    )


def fifty_labels() -> list[TaskLabels]:
    # 15 easy, 20 medium, 15 hard, five themes.
    mix = ["easy"] * 15 + ["medium"] * 20 + ["hard"] * 15
    return [TaskLabels(f"task_{index:02d}", difficulty, THEMES[index % 5]) for index, difficulty in enumerate(mix)]


def write_dealt_fifty(tasks_dir: Path) -> dict[str, str]:
    dealt = deal_splits(fifty_labels())
    for task in fifty_labels():
        write_toml_only_task(tasks_dir, task.id, dealt[task.id], task.difficulty, task.theme)
    return dealt


def test_split_check_accepts_the_dealt_fifty(tmp_path):
    write_dealt_fifty(tmp_path)
    assert split_problems("bug_fix", tmp_path, pinned_to_search=()) == []


def test_split_check_names_a_task_moved_by_hand(tmp_path):
    dealt = write_dealt_fifty(tmp_path)
    # Swap a search task and a held-out task of the same difficulty: sizes and quotas still hold.
    hard = [task.id for task in fifty_labels() if task.difficulty == "hard"]
    search_id = next(task_id for task_id in hard if dealt[task_id] == "search")
    heldout_id = next(task_id for task_id in hard if dealt[task_id] == "heldout")
    for task_id, split in ((search_id, "heldout"), (heldout_id, "search")):
        toml = tmp_path / task_id / "task.toml"
        toml.write_text(toml.read_text().replace(f'split = "{dealt[task_id]}"', f'split = "{split}"'))
    problems = split_problems("bug_fix", tmp_path, pinned_to_search=())
    assert f"{search_id} is in 'heldout'; the deal puts it in 'search'" in problems
    assert f"{heldout_id} is in 'search'; the deal puts it in 'heldout'" in problems


def test_split_check_reports_a_split_short_of_its_difficulty_quota(tmp_path):
    # Every hard task in search: the sizes are right, the mix is not.
    layout = [("search", "hard")] * 15 + [("search", "easy")] * 15 + [("validation", "easy")] * 8
    layout += [("heldout", "medium")] * 12
    for index, (split, difficulty) in enumerate(layout):
        write_toml_only_task(tmp_path, f"task_{index:02d}", split, difficulty)
    problems = split_problems("bug_fix", tmp_path, pinned_to_search=())
    assert any("'validation' has 0 hard" in problem for problem in problems), problems


def test_split_check_reports_wrong_sizes(tmp_path):
    for index in range(3):
        write_toml_only_task(tmp_path, f"task_{index:02d}", "search", "easy")
    problems = split_problems("bug_fix", tmp_path, pinned_to_search=())
    assert "split 'search' has 3 tasks; the target is 30" in problems


def test_split_check_reports_a_task_without_a_theme(tmp_path):
    write_toml_only_task(tmp_path, "task_00", "search", "easy")
    toml = tmp_path / "task_00" / "task.toml"
    toml.write_text(toml.read_text().replace('theme = "parsing"\n', ""))
    problems = split_problems("bug_fix", tmp_path, pinned_to_search=())
    assert any("task_00" in problem and "'theme' is required" in problem for problem in problems), problems


# ---------------------------------------------------------------- the checks themselves


def copy_task(suite_name: str, task_id: str, destination: Path) -> Path:
    shutil.copytree(default_tasks_dir(suite_name) / task_id, destination / task_id,
                    ignore=shutil.ignore_patterns("__pycache__"))  # fmt: skip
    return destination / task_id


def test_a_broken_sibling_task_does_not_fail_another_tasks_check(tmp_path):
    copy_task("bug_fix", "sales_summary", tmp_path)
    (tmp_path / "half_written").mkdir()
    (tmp_path / "half_written" / "task.toml").write_text('id = "half_written"\n')
    assert check_task("bug_fix", "sales_summary", tmp_path) == []
    assert check_task("bug_fix", "half_written", tmp_path)[0].startswith("format: ")


def test_a_missing_difficulty_is_a_format_problem(tmp_path):
    task_dir = copy_task("python_functions", "slugify", tmp_path)
    toml = task_dir / "task.toml"
    toml.write_text("".join(line for line in toml.read_text().splitlines(keepends=True) if "difficulty" not in line))
    assert check_task("python_functions", "slugify", tmp_path) == [
        "format: task.toml needs a difficulty, one of ('easy', 'medium', 'hard')"
    ]


def test_a_reference_that_fails_is_a_p2_problem(tmp_path):
    task_dir = copy_task("python_functions", "slugify", tmp_path)
    (task_dir / "reference.py").write_text("def slugify(text):\n    return text\n")
    [problem] = check_task("python_functions", "slugify", tmp_path)
    assert problem.startswith("P2: reference.py must score 1.0")


def test_bug_fix_code_that_already_passes_is_a_p2_problem(tmp_path):
    task_dir = copy_task("bug_fix", "sales_summary", tmp_path)
    shutil.copy(task_dir / "fix" / "parsing.py", task_dir / "src" / "parsing.py")
    problems = check_task("bug_fix", "sales_summary", tmp_path)
    assert any(problem.startswith("P2: the shipped code must fail") for problem in problems), problems
    assert any("identical to src/parsing.py" in problem for problem in problems), problems


def test_a_fix_for_a_file_that_was_not_shipped_is_a_format_problem(tmp_path):
    task_dir = copy_task("bug_fix", "sales_summary", tmp_path)
    (task_dir / "fix" / "extra.py").write_text("X = 1\n")
    problems = check_task("bug_fix", "sales_summary", tmp_path)
    assert any("fix/extra.py has no counterpart" in problem for problem in problems), problems


def test_a_workspace_reference_that_disagrees_with_the_answers_is_a_p2_problem(tmp_path):
    task_dir = copy_task("workspace_questions", "incident_error_count", tmp_path)
    toml = task_dir / "task.toml"
    toml.write_text(toml.read_text().replace('answers = ["29"]', 'answers = ["30"]'))
    [problem] = check_task("workspace_questions", "incident_error_count", tmp_path)
    assert problem.startswith("P2: the answer reference.py computes from the fixtures, '29', must score 1.0")
    assert "30" not in problem.split("must score")[0]


def test_a_crashing_workspace_reference_is_a_p2_problem(tmp_path):
    task_dir = copy_task("workspace_questions", "incident_error_count", tmp_path)
    (task_dir / "reference.py").write_text("raise SystemExit('boom')\n")
    [problem] = check_task("workspace_questions", "incident_error_count", tmp_path)
    assert problem == "P2: reference.py exited with code 1: boom"


def test_the_workspace_reference_sees_only_the_fixtures(tmp_path):
    task_dir = copy_task("workspace_questions", "incident_error_count", tmp_path)
    # A reference that peeks at task.toml (beside it in the task dir, never in the workdir) fails.
    (task_dir / "reference.py").write_text("print(open('task.toml').read())\n")
    [problem] = check_task("workspace_questions", "incident_error_count", tmp_path)
    assert "FileNotFoundError" in problem


def test_leak_check_flags_a_detail_that_shows_a_hidden_value():
    secrets = hidden_strings([{"total": 1234, "name": "hello-world"}, "xy"])
    assert "hello-world" in secrets and "1234" in secrets
    assert "xy" not in secrets and len("xy") < MIN_LEAK_CHECK_CHARS
    [problem] = leak_problems("x", Grade(reward=0.0, detail="expected hello-world, got nope"), secrets)
    assert problem.startswith("leak: ")
    assert leak_problems("x", Grade(reward=0.0, detail="passed 3/8 hidden cases"), secrets) == []


def test_leak_check_ignores_hidden_values_that_are_the_graders_own_words():
    secrets = hidden_strings(["wrong answer", "passed"])
    assert leak_problems("x", Grade(reward=0.5, detail="passed 1/2 hidden cases; failures: 1 wrong answer"), secrets) == []


# ---------------------------------------------------------------- the command


def run_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=120)


def test_script_passes_a_valid_task():
    completed = run_script("bug_fix", "sales_summary")
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ok    bug_fix/sales_summary" in completed.stdout


def test_script_fails_with_the_task_and_the_reason(tmp_path):
    task_dir = copy_task("workspace_questions", "incident_error_count", tmp_path)
    toml = task_dir / "task.toml"
    toml.write_text(toml.read_text().replace('answers = ["29"]', 'answers = ["30"]'))
    completed = run_script("workspace_questions", "--tasks-dir", str(tmp_path))
    assert completed.returncode == 1
    assert "FAIL  workspace_questions/incident_error_count" in completed.stdout
    assert "P2: the answer reference.py computes" in completed.stdout


def test_script_rejects_an_unknown_suite():
    completed = run_script("no_such_suite")
    assert completed.returncode == 2
    assert "unknown suite" in completed.stderr


def test_script_reports_an_unknown_task_id():
    completed = run_script("bug_fix", "no_such_task")
    assert completed.returncode == 1
    assert "no task directory" in completed.stdout


def test_script_splits_flag_reports_the_table(tmp_path):
    for index, split in enumerate(("search", "validation", "heldout")):
        write_toml_only_task(tmp_path, f"task_{index:02d}", split, "easy")
    completed = run_script("bug_fix", "task_00", "--tasks-dir", str(tmp_path), "--splits")
    assert completed.returncode == 1  # task_00 is not a whole task, and the splits are not final
    assert "splits: not final" in completed.stdout
    for split in TARGET_SPLIT_SIZES:
        assert split in completed.stdout


def test_a_stray_file_in_the_task_directory_is_a_format_problem(tmp_path):
    task_dir = copy_task("workspace_questions", "incident_error_count", tmp_path)
    (task_dir / "generate.py").write_text("print('fixtures')\n")
    [problem] = check_task("workspace_questions", "incident_error_count", tmp_path)
    assert problem.startswith("format: unexpected entries in the task directory: generate.py")


@pytest.mark.parametrize("suite_name", sorted(CHECKED_SUITES))
def test_script_splits_flag_passes_on_every_shipped_suite(suite_name):
    completed = run_script(suite_name, "no_such_task", "--splits")
    # The task id fails on purpose (it keeps the run short); the split verdict is what is checked.
    assert "splits: final" in completed.stdout, completed.stdout


# ---------------------------------------------------------------- the dealing command


def run_deal_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(DEAL_SCRIPT), *args], capture_output=True, text=True, timeout=120)


def copy_task_tomls(suite_name: str, destination: Path) -> None:
    for task_id in task_ids(suite_name):
        (destination / task_id).mkdir(parents=True)
        shutil.copy(default_tasks_dir(suite_name) / task_id / "task.toml", destination / task_id / "task.toml")


@pytest.mark.parametrize("suite_name", sorted(CHECKED_SUITES))
def test_deal_script_finds_nothing_to_move_in_a_shipped_suite(suite_name):
    completed = run_deal_script(suite_name)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "0 tasks to move" in completed.stdout
    for split in TARGET_SPLIT_SIZES:
        assert split in completed.stdout


def test_deal_script_lists_moves_and_writes_only_the_split_line(tmp_path):
    copy_task_tomls("bug_fix", tmp_path)
    shipped, labels, _ = shipped_splits("bug_fix")
    moved_id = next(task.id for task in labels if shipped[task.id] == "heldout")
    toml = tmp_path / moved_id / "task.toml"
    original = toml.read_text()
    toml.write_text(original.replace('split = "heldout"', 'split = "search"'))

    dry = run_deal_script("bug_fix", "--tasks-dir", str(tmp_path))
    assert dry.returncode == 1  # a move is pending and was not written
    assert f"{moved_id}: search -> heldout" in dry.stdout
    assert toml.read_text() != original  # nothing written without --write

    written = run_deal_script("bug_fix", "--tasks-dir", str(tmp_path), "--write")
    assert written.returncode == 0, written.stdout + written.stderr
    assert toml.read_text() == original
    assert "0 tasks to move" in run_deal_script("bug_fix", "--tasks-dir", str(tmp_path)).stdout


def test_deal_script_refuses_a_suite_with_an_unreadable_task(tmp_path):
    copy_task_tomls("workspace_questions", tmp_path)
    (tmp_path / "incident_error_count" / "task.toml").write_text('id = "incident_error_count"\nsplit = "search"\n')
    completed = run_deal_script("workspace_questions", "--tasks-dir", str(tmp_path), "--write")
    assert completed.returncode == 1
    assert "incident_error_count" in completed.stdout + completed.stderr
