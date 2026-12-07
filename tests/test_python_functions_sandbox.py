"""python_functions with an execution backend: hidden cases run in a separate no-network container.

The backend here is a fake that records the ContainerRun and executes its argv on the host (with
this interpreter for the image's `python`), so the grading logic is exercised without Docker.
The real container is tested in test_sandbox_docker.py.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from hive.agents.process import ProcessOutcome
from hive.contracts import SPLITS, AgentResult, Usage
from hive.sandbox.docker import ContainerRun
from hive.sandbox.images import PYTHON_IMAGE
from hive.suites.python_functions import PythonFunctionsSuite
from hive.suites.python_functions.suite import DEFAULT_TASKS_DIR, RUNNER

COMPLETED = AgentResult(status="completed", final_text="done", usage=Usage(), wall_clock_s=1.0)
TASKS_DIR = DEFAULT_TASKS_DIR


class HostExecutingBackend:
    """DockerBackend's verifier interface, run on the host."""

    def __init__(self, *, timed_out: bool = False, launch_error: OSError | None = None):
        self.runs: list[tuple[ContainerRun, bool]] = []
        self.checked: list[str] = []
        self.timed_out = timed_out
        self.launch_error = launch_error

    def check_image(self, spec):
        self.checked.append(spec.tag)

    def run_isolated(self, run: ContainerRun, *, allow_suite_data: bool = False) -> ProcessOutcome:
        self.runs.append((run, allow_suite_data))
        if self.launch_error is not None:
            return ProcessOutcome(b"", b"", None, False, self.launch_error)
        if self.timed_out:
            return ProcessOutcome(b"", b"", None, True, None)
        argv = [sys.executable if run.argv[0] == PYTHON_IMAGE.executable else run.argv[0], *run.argv[1:]]
        completed = subprocess.run(argv, cwd=run.cwd, capture_output=True, timeout=30)
        run.stdout_path.write_bytes(completed.stdout)
        run.stderr_path.write_bytes(completed.stderr)
        return ProcessOutcome(completed.stdout, completed.stderr, completed.returncode, False, None)


def sandboxed_suite(backend) -> PythonFunctionsSuite:
    suite = PythonFunctionsSuite()
    suite.use_sandbox(backend)
    return suite


def grade(suite, task_id: str, solution: str, workdir: Path):
    task = next(t for split in SPLITS for t in suite.tasks(split) if t.id == task_id)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "solution.py").write_text(solution)
    return suite.grade(task, COMPLETED, workdir)


def test_use_sandbox_checks_the_verifier_image_up_front():
    backend = HostExecutingBackend()
    sandboxed_suite(backend)
    assert backend.checked == [PYTHON_IMAGE.tag]


def test_the_reference_solution_still_grades_one(tmp_path):
    backend = HostExecutingBackend()
    reference = (TASKS_DIR / "slugify" / "reference.py").read_text()
    assert grade(sandboxed_suite(backend), "slugify", reference, tmp_path / "w").reward == 1.0


def test_the_verifier_runs_with_only_the_solution_copy_runner_and_that_tasks_cases(tmp_path):
    backend = HostExecutingBackend()
    grade(sandboxed_suite(backend), "slugify", "def slugify(text):\n    return text\n", tmp_path / "w")
    [(run, allow_suite_data)] = backend.runs
    assert run.image == PYTHON_IMAGE
    assert allow_suite_data  # the cases are mounted into the verifier, and only there
    mounted = {(mount.path, mount.writable) for mount in run.mounts}
    cases = (TASKS_DIR / "slugify" / "cases.json").resolve()
    assert (cases, False) in mounted and (RUNNER.resolve(), False) in mounted
    # The grading dir (a temp dir, gone by now) is the only writable mount, and the cwd.
    [grading_dir] = [path for path, writable in mounted if writable]
    assert run.cwd == grading_dir and len(mounted) == 3
    assert run.argv == ("python", "-I", str(RUNNER.resolve()), str(grading_dir / "solution.py"), str(cases), "slugify")
    assert not [path for path, _ in mounted if path == (tmp_path / "w").resolve()]  # never the agent's workdir


def test_the_result_line_is_read_from_outside_every_mount(tmp_path):
    backend = HostExecutingBackend()
    grade(sandboxed_suite(backend), "slugify", "def slugify(text):\n    return text\n", tmp_path / "w")
    [(run, _)] = backend.runs
    for mount in run.mounts:
        assert not run.stdout_path.resolve().is_relative_to(mount.path)


def test_a_timeout_in_the_container_grades_zero(tmp_path):
    result = grade(sandboxed_suite(HostExecutingBackend(timed_out=True)), "slugify", "x = 1\n", tmp_path / "w")
    assert result.reward == 0.0 and result.detail == "grading timed out"


def test_a_container_that_cannot_start_is_a_grader_error_not_a_zero(tmp_path):
    suite = sandboxed_suite(HostExecutingBackend(launch_error=OSError("docker run failed: no such image")))
    with pytest.raises(OSError, match="no such image"):
        grade(suite, "slugify", "x = 1\n", tmp_path / "w")


def test_without_a_sandbox_grading_runs_on_the_host_as_before(tmp_path, monkeypatch):
    calls = []
    original = subprocess.Popen

    def recording(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recording)
    reference = (TASKS_DIR / "slugify" / "reference.py").read_text()
    assert grade(PythonFunctionsSuite(), "slugify", reference, tmp_path / "w").reward == 1.0
    assert calls and calls[0][0] == sys.executable
