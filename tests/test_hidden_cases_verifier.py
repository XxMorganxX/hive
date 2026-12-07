"""Adversarial tests for the hidden-case verifier shared by python_functions and bug_fix.

P8: a fault of the grader itself (its runner or cases missing, a broken image, a grading
directory it can't write) must surface as an exception, which the evaluator records as a
grader_error, never as a reward of 0 that looks like the candidate's failure. A fault of the
candidate (a crash, an exit, a timeout, a flood of output) stays a scored 0.

P2: nothing the candidate controls may hang the grader or put arbitrary text into the detail
the overseer reads.
"""

from __future__ import annotations

import json
import os
import signal
import time
from pathlib import Path

import pytest

import hive.suites.hidden_cases.verifier as verifier
from hive.agents.process import ProcessOutcome
from hive.contracts import SPLITS, AgentResult, Usage
from hive.suites.bug_fix import BugFixSuite
from hive.suites.hidden_cases import GraderError, copy_graded_files
from hive.suites.python_functions import PythonFunctionsSuite
from hive.suites.python_functions.suite import DEFAULT_TASKS_DIR

COMPLETED = AgentResult(status="completed", final_text="done", usage=Usage(), wall_clock_s=1.0)
REFERENCE = (DEFAULT_TASKS_DIR / "slugify" / "reference.py").read_text()
WRONG = "def slugify(text):\n    return text\n"


def slugify_task(suite):
    return next(task for split in SPLITS for task in suite.tasks(split) if task.id == "slugify")


def grade(suite, solution: str, workdir: Path):
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "solution.py").write_text(solution)
    return suite.grade(slugify_task(suite), COMPLETED, workdir)


@pytest.fixture
def suite():
    return PythonFunctionsSuite()


def write_slugify_copy(tmp_path: Path) -> Path:
    """A private copy of the slugify task, so a test can break its cases.json."""
    tasks = tmp_path / "tasks"
    (tasks / "slugify").mkdir(parents=True)
    for name in ("task.toml", "stub.py", "cases.json", "reference.py"):
        (tasks / "slugify" / name).write_text((DEFAULT_TASKS_DIR / "slugify" / name).read_text())
    return tasks


# ---------------------------------------------------------------- grader faults are errors, not zeros


def test_a_missing_runner_is_a_grader_error_not_a_zero(suite, tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "RUNNER", tmp_path / "no-such-runner.py")
    with pytest.raises(GraderError, match="did not start"):
        grade(suite, WRONG, tmp_path / "w")


def test_a_broken_runner_is_a_grader_error_not_a_zero(suite, tmp_path, monkeypatch):
    broken = tmp_path / "runner.py"
    broken.write_text("raise ImportError('the runner itself is broken')\n")
    monkeypatch.setattr(verifier, "RUNNER", broken)
    with pytest.raises(GraderError):
        grade(suite, REFERENCE, tmp_path / "w")


def test_a_missing_cases_file_is_a_grader_error_not_a_zero(tmp_path):
    tasks = write_slugify_copy(tmp_path)
    suite = PythonFunctionsSuite({"tasks_dir": str(tasks)})
    (tasks / "slugify" / "cases.json").unlink()
    with pytest.raises(GraderError):
        grade(suite, REFERENCE, tmp_path / "w")


def test_a_cases_file_that_changed_since_loading_is_a_grader_error(tmp_path):
    tasks = write_slugify_copy(tmp_path)
    suite = PythonFunctionsSuite({"tasks_dir": str(tasks)})
    cases = json.loads((tasks / "slugify" / "cases.json").read_text())
    (tasks / "slugify" / "cases.json").write_text(json.dumps(cases[:1]))
    with pytest.raises(GraderError, match="cases"):
        grade(suite, REFERENCE, tmp_path / "w")


def test_a_grading_directory_that_cannot_be_written_is_a_grader_error(tmp_path):
    workdir = tmp_path / "w"
    workdir.mkdir()
    (workdir / "solution.py").write_text(WRONG)
    grading_dir = tmp_path / "grading"
    grading_dir.mkdir()
    grading_dir.chmod(0o500)
    try:
        with pytest.raises(GraderError):
            copy_graded_files(workdir, ["solution.py"], grading_dir)
    finally:
        grading_dir.chmod(0o700)


def test_an_unreadable_graded_file_is_the_candidates_fault(tmp_path):
    workdir = tmp_path / "w"
    workdir.mkdir()
    (workdir / "solution.py").write_text(WRONG)
    (workdir / "solution.py").chmod(0o000)
    try:
        problem = copy_graded_files(workdir, ["solution.py"], tmp_path)
    finally:
        (workdir / "solution.py").chmod(0o600)
    assert problem is not None and "could not read solution.py" in problem


class SilentContainerBackend:
    """A verifier container that exits without printing anything, as a broken image would."""

    def __init__(self, returncode: int):
        self.returncode = returncode

    def check_image(self, spec):
        pass

    def run_isolated(self, run, *, allow_suite_data=False):
        return ProcessOutcome(b"", b"python: not found\n", self.returncode, False, None)


@pytest.mark.parametrize("returncode", [126, 127, 1])
def test_a_verifier_container_whose_runner_never_starts_is_a_grader_error(suite, tmp_path, returncode):
    suite.use_sandbox(SilentContainerBackend(returncode))
    with pytest.raises(GraderError, match="did not start"):
        grade(suite, REFERENCE, tmp_path / "w")


# ---------------------------------------------------------------- candidate faults stay zeros


def test_a_solution_that_kills_its_own_runner_still_scores_zero(suite, tmp_path):
    result = grade(suite, "import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n", tmp_path / "w")
    assert result.reward == 0.0 and "without a result" in result.detail


def test_a_solution_that_exits_the_interpreter_still_scores_zero(suite, tmp_path):
    result = grade(suite, "import os\nos._exit(3)\n", tmp_path / "w")
    assert result.reward == 0.0 and "without a result" in result.detail


def test_a_syntax_error_still_scores_zero(suite, tmp_path):
    result = grade(suite, "def slugify(text)\n", tmp_path / "w")
    assert result.reward == 0.0 and "SyntaxError" in result.detail


def test_a_solution_writing_a_fake_ready_line_is_not_a_grader_error(suite, tmp_path):
    # It can only append after the runner's own line, so it can't make its failure look like the grader's.
    solution = "import os\nfor fd in range(3, 10):\n    try:\n        os.write(fd, b'garbage\\n')\n    except OSError:\n        pass\nos._exit(0)\n"
    result = grade(suite, solution, tmp_path / "w")
    assert result.reward == 0.0


# ---------------------------------------------------------------- nothing the candidate does hangs the grader


def test_a_child_that_escapes_the_process_group_does_not_hang_grading(tmp_path):
    suite = PythonFunctionsSuite({"grade_timeout_s": 5})
    pid_file = tmp_path / "escaped.pid"
    solution = REFERENCE + (
        "\nimport os, time\n"
        "if os.fork() == 0:\n"
        "    os.setsid()\n"
        f"    open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
        "    time.sleep(30)\n"
        "    os._exit(0)\n"
    )
    started = time.monotonic()
    try:
        result = grade(suite, solution, tmp_path / "w")
        elapsed = time.monotonic() - started
    finally:
        for _ in range(50):
            if pid_file.exists() and pid_file.read_text():
                try:
                    os.kill(int(pid_file.read_text()), signal.SIGKILL)
                except ProcessLookupError:
                    pass
                break
            time.sleep(0.1)
    assert elapsed < 4, f"grading waited {elapsed:.1f}s on a process the runner left behind"
    assert result.reward == 1.0, result.detail


def test_a_flood_of_output_on_the_result_stream_is_capped_and_scores_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "MAX_RUNNER_OUTPUT_BYTES", 100_000)
    suite = PythonFunctionsSuite({"grade_timeout_s": 20})
    solution = (
        "import os\nblock = b'x' * 65536\nfds = []\n"
        "for fd in range(3, 10):\n    try:\n        os.write(fd, b'')\n        fds.append(fd)\n"
        "    except OSError:\n        pass\n"
        "while True:\n    for fd in fds:\n        os.write(fd, block)\n"
    )
    started = time.monotonic()
    result = grade(suite, solution, tmp_path / "w")
    assert time.monotonic() - started < 10  # stopped at the cap, not at the timeout
    assert result.reward == 0.0 and "more than" in result.detail


# ---------------------------------------------------------------- the detail carries no candidate-chosen text


def test_exception_names_that_are_not_short_identifiers_are_not_echoed(suite, tmp_path):
    solution = (
        "class Leak(Exception):\n    pass\n"
        "Leak.__name__ = 'the expected value is hello-world ' * 20\n"
        "def slugify(text):\n    raise Leak()\n"
    )
    result = grade(suite, solution, tmp_path / "w")
    assert result.reward == 0.0
    assert "expected value" not in result.detail and len(result.detail) < 200


def test_a_load_error_name_that_is_not_a_short_identifier_is_not_echoed(suite, tmp_path):
    result = grade(suite, "raise type('secret text ' * 30, (Exception,), {})()\n", tmp_path / "w")
    assert result.reward == 0.0
    assert "secret" not in result.detail and len(result.detail) < 200


def test_ordinary_exception_names_are_still_reported(suite, tmp_path):
    result = grade(suite, "class ParseError(ValueError):\n    pass\ndef slugify(text):\n    raise ParseError()\n",
                   tmp_path / "w")  # fmt: skip
    assert "ParseError" in result.detail


def test_many_distinct_exception_names_are_summarized(suite, tmp_path):
    solution = (
        "import itertools\n_n = itertools.count()\n"
        "def slugify(text):\n    raise type(f'Kind{next(_n)}', (Exception,), {})()\n"
    )
    result = grade(suite, solution, tmp_path / "w")
    assert result.reward == 0.0
    assert sum(f"Kind{i}" in result.detail for i in range(20)) <= verifier.MAX_SHOWN_FAILURE_KINDS
    assert "other" in result.detail


# ---------------------------------------------------------------- graded files


def test_an_oversized_graded_file_scores_zero_without_being_run(suite, tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "MAX_GRADED_FILE_BYTES", 1_000)
    result = grade(suite, REFERENCE + "\n# " + "x" * 2_000 + "\n", tmp_path / "w")
    assert result.reward == 0.0 and "larger than" in result.detail


def test_a_fifo_in_place_of_a_graded_file_is_not_read(suite, tmp_path):
    workdir = tmp_path / "w"
    workdir.mkdir()
    os.mkfifo(workdir / "solution.py")
    result = suite.grade(slugify_task(suite), COMPLETED, workdir)
    assert result.reward == 0.0 and "not found" in result.detail


def test_bug_fix_rejects_a_module_beside_a_nested_entry_that_shadows_the_standard_library(tmp_path):
    # The entry's directory goes first on sys.path, so app/json.py would shadow json there.
    task_dir = tmp_path / "tasks" / "nested_entry"
    (task_dir / "src" / "app").mkdir(parents=True)
    (task_dir / "fix" / "app").mkdir(parents=True)
    (task_dir / "task.toml").write_text(
        'id = "nested_entry"\nsplit = "search"\ndifficulty = "easy"\ntheme = "money_numbers"\nentry = "app/main.py"\n'
        'function = "total"\nsymptom = "Totals are wrong."\n'
    )
    (task_dir / "src" / "app" / "main.py").write_text("import json\n\ndef total(items):\n    return 0\n")
    (task_dir / "src" / "app" / "json.py").write_text("x = 1\n")
    (task_dir / "fix" / "app" / "main.py").write_text("def total(items):\n    return len(items)\n")
    (task_dir / "cases.json").write_text(json.dumps([{"args": [[1]], "expected": 1}]))
    with pytest.raises(ValueError, match="shadows the standard library"):
        BugFixSuite({"tasks_dir": str(tmp_path / "tasks")})
