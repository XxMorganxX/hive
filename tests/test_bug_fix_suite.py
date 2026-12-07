"""Tests for the bug_fix suite: task loading, multi-file grading and the shared verifier.

The P2 checks on every shipped task run in test_suite_tasks.py.
"""

from __future__ import annotations

import json
import string
import subprocess
import sys
from pathlib import Path

import pytest

from hive.agents.process import ProcessOutcome
from hive.contracts import SPLITS, AgentResult, Suite, Task, Usage
from hive.sandbox.images import PYTHON_IMAGE
from hive.suites.bug_fix import BugFixSuite
from hive.suites.bug_fix.suite import DEFAULT_TASKS_DIR, INSTRUCTION_TEMPLATE, MAX_SOURCE_BYTES
from hive.suites.hidden_cases import RUNNER
from hive.suites.task_checks import split_problems

COMPLETED = AgentResult(status="completed", final_text="done", usage=Usage(), wall_clock_s=1.0)


def all_tasks(suite: BugFixSuite) -> list[Task]:
    return [task for split in SPLITS for task in suite.tasks(split)]


def write_task(tasks_dir: Path, task_id: str = "price_sum", *, sources=None, fixes=None, cases=None, **fields) -> Path:
    task_dir = tasks_dir / task_id
    config = {"id": task_id, "split": "search", "difficulty": "easy", "theme": "money_numbers", "entry": "shop.py",
              "function": "total", "symptom": "Totals are off by one item."}  # fmt: skip
    config.update(fields)
    (task_dir / "src").mkdir(parents=True)
    (task_dir / "fix").mkdir()
    lines = [f"{key} = {json.dumps(value)}" for key, value in config.items() if value is not None]
    (task_dir / "task.toml").write_text("\n".join(lines) + "\n")
    sources = sources if sources is not None else {
        "shop.py": "from prices import price\n\ndef total(items):\n    return sum(price(i) for i in items[1:])\n",
        "prices.py": "PRICES = {'a': 2, 'b': 3}\n\ndef price(item):\n    return PRICES[item]\n",
    }
    for relative, text in sources.items():
        (task_dir / "src" / relative).parent.mkdir(parents=True, exist_ok=True)
        (task_dir / "src" / relative).write_text(text)
    fixes = fixes if fixes is not None else {
        "shop.py": "from prices import price\n\ndef total(items):\n    return sum(price(i) for i in items)\n"
    }
    for relative, text in fixes.items():
        (task_dir / "fix" / relative).write_text(text)
    cases = cases if cases is not None else [
        {"args": [["a", "b"]], "expected": 5}, {"args": [[]], "expected": 0}, {"args": [["b"]], "expected": 3}
    ]
    (task_dir / "cases.json").write_text(json.dumps(cases))
    return task_dir


def grade(suite: BugFixSuite, task: Task, files: dict[str, str], workdir: Path):
    workdir.mkdir(parents=True, exist_ok=True)
    for relative, text in files.items():
        (workdir / relative).parent.mkdir(parents=True, exist_ok=True)
        (workdir / relative).write_text(text)
    return suite.grade(task, COMPLETED, workdir)


@pytest.fixture(scope="module")
def suite() -> BugFixSuite:
    return BugFixSuite()


@pytest.fixture
def custom(tmp_path):
    write_task(tmp_path / "tasks")
    suite = BugFixSuite({"tasks_dir": str(tmp_path / "tasks")})
    return suite, suite.tasks("search")[0]


# ---------------------------------------------------------------- shipped data and contract shape


def test_suite_satisfies_the_suite_protocol(suite):
    assert isinstance(suite, Suite)
    assert suite.name == "bug_fix"


def test_splits_are_disjoint_by_task_id(suite):
    ids = [task.id for task in all_tasks(suite)]
    assert len(ids) == len(set(ids))


def test_splits_have_their_final_sizes_and_difficulty_mix(suite):
    # Unconditional, unlike the authoring-time check in test_suite_tasks.py: bug_fix is at its
    # final 50 tasks, so its splits are the ones experiments score on (AUTHORING.md, "Splits").
    assert {split: len(suite.tasks(split)) for split in SPLITS} == {"search": 30, "validation": 8, "heldout": 12}
    assert split_problems("bug_fix") == []


def test_worked_examples_stay_in_search(suite):
    # The scripted dry-run seed ships these tasks' fixes, so they must never be validation or held-out.
    search = {task.id for task in suite.tasks("search")}
    assert {"sales_summary", "expression_evaluator"} <= search


def test_workspace_holds_the_shipped_source_tree(suite):
    task = next(task for task in all_tasks(suite) if task.id == "sales_summary")
    assert set(task.workspace_files) == {"report.py", "parsing.py"}
    assert task.workspace_files["parsing.py"] == (DEFAULT_TASKS_DIR / "sales_summary" / "src" / "parsing.py").read_text()


def test_instruction_has_the_symptom_entry_and_function_but_no_placeholders(suite):
    # A symptom may quote prices ("paid $10"), so look for the template's own placeholders, not any "$".
    placeholders = string.Template(INSTRUCTION_TEMPLATE.read_text()).get_identifiers()
    assert set(placeholders) == {"symptom", "entry", "function_name"}
    for task in all_tasks(suite):
        for name in placeholders:
            assert f"${name}" not in task.instruction and f"${{{name}}}" not in task.instruction
        assert "standard library" in task.instruction
    task = next(task for task in all_tasks(suite) if task.id == "expression_evaluator")
    assert "`calc.py`" in task.instruction and "`evaluate`" in task.instruction
    assert "-4 ** 2" in task.instruction


def test_describe_mentions_no_task_id_entry_or_function(suite):
    description = suite.describe()
    assert "hidden" in description
    for task_dir in DEFAULT_TASKS_DIR.iterdir():
        if task_dir.is_dir():
            assert task_dir.name not in description
    for word in ("summarize", "evaluate(", "report.py", "calc.py", "parsing.py"):
        assert word not in description


def test_metric_is_the_mean_fraction_of_hidden_cases_passed(suite):
    assert suite.metric().name == "mean_fraction_of_hidden_cases_passed"
    assert suite.metric().description.strip()


# ---------------------------------------------------------------- grading


def test_fix_in_a_helper_module_is_graded_through_the_entry_module(custom, tmp_path):
    suite, task = custom
    fixed_helper = {**task.workspace_files, "shop.py": "from prices import price\n\ndef total(items):\n    return sum(map(price, items))\n"}
    result = grade(suite, task, fixed_helper, tmp_path / "w")
    assert result.reward == 1.0, result.detail


def test_shipped_buggy_code_earns_partial_credit(custom, tmp_path):
    suite, task = custom
    result = grade(suite, task, dict(task.workspace_files), tmp_path / "w")
    assert result.reward == pytest.approx(1 / 3)
    assert result.detail == "passed 1/3 hidden cases; failures: 2 wrong answer"


def test_files_the_agent_adds_are_not_graded(custom, tmp_path):
    suite, task = custom
    # The fix lives in a new module the entry imports; it is not copied, so the import fails.
    files = {**task.workspace_files, "shop.py": "from newhelper import total\n", "newhelper.py": "def total(i):\n    return 0\n"}
    result = grade(suite, task, files, tmp_path / "w")
    assert result.reward == 0.0
    assert result.detail == "the code failed to load: ModuleNotFoundError"


def test_a_deleted_shipped_file_grades_zero(custom, tmp_path):
    suite, task = custom
    files = dict(task.workspace_files)
    del files["prices.py"]
    result = grade(suite, task, files, tmp_path / "w")
    assert result.reward == 0.0 and result.detail == "prices.py not found"


def test_a_symlinked_shipped_file_is_refused(custom, tmp_path):
    suite, task = custom
    workdir = tmp_path / "w"
    grade(suite, task, dict(task.workspace_files), workdir)
    (workdir / "shop.py").unlink()
    (workdir / "shop.py").symlink_to(tmp_path / "tasks" / "price_sum" / "fix" / "shop.py")
    result = suite.grade(task, COMPLETED, workdir)
    assert result.reward == 0.0 and "symbolic link" in result.detail


def test_a_symlinked_directory_on_the_path_is_refused(tmp_path):
    sources = {"shop.py": "from pkg.prices import price\n\ndef total(items):\n    return sum(map(price, items))\n",
               "pkg/__init__.py": "", "pkg/prices.py": "def price(item):\n    return {'a': 2, 'b': 3}[item] + 1\n"}  # fmt: skip
    write_task(tmp_path / "tasks", sources=sources, fixes={"shop.py": sources["shop.py"] + "# fixed\n"})
    suite = BugFixSuite({"tasks_dir": str(tmp_path / "tasks")})
    task = suite.tasks("search")[0]
    elsewhere = tmp_path / "elsewhere"  # a correct pkg/ outside the workdir
    elsewhere.mkdir()
    (elsewhere / "__init__.py").write_text("")
    (elsewhere / "prices.py").write_text("def price(item):\n    return {'a': 2, 'b': 3}[item]\n")
    workdir = tmp_path / "w"
    grade(suite, task, {"shop.py": sources["shop.py"]}, workdir)
    (workdir / "pkg").symlink_to(elsewhere, target_is_directory=True)
    result = suite.grade(task, COMPLETED, workdir)
    assert result.reward == 0.0 and "symbolic link" in result.detail


def test_subpackages_import(tmp_path):
    sources = {"shop.py": "from pkg.prices import price\n\ndef total(items):\n    return sum(map(price, items))\n",
               "pkg/__init__.py": "", "pkg/prices.py": "def price(item):\n    return {'a': 2, 'b': 3}[item] + 1\n"}  # fmt: skip
    fixes = {"pkg/prices.py": "def price(item):\n    return {'a': 2, 'b': 3}[item]\n"}
    write_task(tmp_path / "tasks", sources=sources, fixes={})
    (tmp_path / "tasks" / "price_sum" / "fix" / "pkg").mkdir()
    (tmp_path / "tasks" / "price_sum" / "fix" / "pkg" / "prices.py").write_text(fixes["pkg/prices.py"])
    suite = BugFixSuite({"tasks_dir": str(tmp_path / "tasks")})
    task = suite.tasks("search")[0]
    assert grade(suite, task, {**sources, **fixes}, tmp_path / "w").reward == 1.0


def test_detail_never_reveals_hidden_inputs_or_expected_values(custom, tmp_path):
    suite, task = custom
    result = grade(suite, task, {**task.workspace_files, "shop.py": "def total(items):\n    return 'nope'\n"}, tmp_path / "w")
    assert "nope" not in result.detail and "'a'" not in result.detail


def test_grading_an_unknown_task_raises(suite, tmp_path):
    with pytest.raises(ValueError, match="no_such_task"):
        suite.grade(Task(id="no_such_task", split="search", instruction="x"), COMPLETED, tmp_path)


# ---------------------------------------------------------------- the docker backend uses the shared verifier


class HostExecutingBackend:
    """DockerBackend's verifier interface, run on the host (see test_python_functions_sandbox.py)."""

    def __init__(self):
        self.runs = []

    def check_image(self, spec):
        pass

    def run_isolated(self, run, *, allow_suite_data=False):
        self.runs.append((run, allow_suite_data))
        argv = [sys.executable if run.argv[0] == PYTHON_IMAGE.executable else run.argv[0], *run.argv[1:]]
        completed = subprocess.run(argv, cwd=run.cwd, capture_output=True, timeout=30)
        return ProcessOutcome(completed.stdout, completed.stderr, completed.returncode, False, None)


def test_container_grading_mounts_only_the_copies_the_runner_and_the_cases(custom, tmp_path):
    suite, task = custom
    backend = HostExecutingBackend()
    suite.use_sandbox(backend)
    fixed = {**task.workspace_files, "shop.py": "from prices import price\n\ndef total(items):\n    return sum(map(price, items))\n"}
    assert grade(suite, task, fixed, tmp_path / "w").reward == 1.0
    [(run, allow_suite_data)] = backend.runs
    assert allow_suite_data
    mounted = {(mount.path, mount.writable) for mount in run.mounts}
    cases = (tmp_path / "tasks" / "price_sum" / "cases.json").resolve()
    assert (cases, False) in mounted and (RUNNER.resolve(), False) in mounted and len(mounted) == 3
    [grading_dir] = [path for path, writable in mounted if writable]
    assert run.argv == ("python", "-I", str(RUNNER.resolve()), str(grading_dir / "shop.py"), str(cases), "total")


# ---------------------------------------------------------------- task data validation


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"difficulty": None}, "difficulty"),
        ({"difficulty": "brutal"}, "difficulty"),
        ({"theme": None}, "'theme' is required"),
        ({"theme": "pricing"}, "theme 'pricing'"),
        ({"entry": "missing.py"}, "entry"),
        ({"entry": "notes.md"}, "entry"),
        ({"function": "not an identifier"}, "function"),
        ({"symptom": "  "}, "symptom"),
        ({"split": "training"}, "split"),
        ({"id": "other_id"}, "does not match"),
        ({"hint": "x"}, "unknown"),
    ],
)
def test_rejects_bad_task_fields(tmp_path, fields, message):
    write_task(tmp_path, **fields)
    with pytest.raises(ValueError, match=message):
        BugFixSuite({"tasks_dir": str(tmp_path)})


def test_rejects_a_module_that_shadows_the_standard_library(tmp_path):
    write_task(tmp_path, sources={"shop.py": "def total(items):\n    return 0\n", "csv.py": "X = 1\n"})
    with pytest.raises(ValueError, match="shadows the standard library"):
        BugFixSuite({"tasks_dir": str(tmp_path)})


def test_rejects_an_id_that_is_not_snake_case(tmp_path):
    write_task(tmp_path, "Price-Sum")
    with pytest.raises(ValueError, match="snake_case"):
        BugFixSuite({"tasks_dir": str(tmp_path)})


def test_rejects_oversized_source(tmp_path):
    write_task(tmp_path, sources={"shop.py": "def total(items):\n    return 0\n" + "#" * MAX_SOURCE_BYTES})
    with pytest.raises(ValueError, match="over"):
        BugFixSuite({"tasks_dir": str(tmp_path)})


def test_rejects_a_symlink_in_the_source_tree(tmp_path):
    task_dir = write_task(tmp_path)
    (task_dir / "src" / "link.py").symlink_to(task_dir / "src" / "prices.py")
    with pytest.raises(ValueError, match="symbolic link"):
        BugFixSuite({"tasks_dir": str(tmp_path)})


def test_ignores_bytecode_caches_left_by_authoring(tmp_path):
    task_dir = write_task(tmp_path)
    (task_dir / "src" / "__pycache__").mkdir()
    (task_dir / "src" / "__pycache__" / "shop.cpython-312.pyc").write_bytes(b"\x00\xff")
    suite = BugFixSuite({"tasks_dir": str(tmp_path)})
    assert set(suite.tasks("search")[0].workspace_files) == {"shop.py", "prices.py"}
