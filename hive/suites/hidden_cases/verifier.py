"""The hidden-case verifier shared by python_functions and bug_fix.

Both suites grade agent-edited Python the same way: copy the graded files out of the
agent's workdir into a fresh temporary grading directory, import the entry module in a
separate process (runner.py), call one function on hidden cases, and score the fraction
that pass. Keeping that in one place means one grader to get right (P2), not two copies
that drift. Each suite decides which files are graded and how its instruction reads.

Nothing hidden is ever written into the agent's workdir, which the overseer later reads
as evidence. Only the files the task shipped are copied, by their relative paths, and a
symbolic link anywhere on such a path is refused: on the container backend an agent could
otherwise point its "solution" at a file on the host, such as a task's reference solution.
Only regular files are read (never a FIFO or device), and none larger than
MAX_GRADED_FILE_BYTES.

Whose fault a failure is (P8). The runner prints a "ready" line once it has loaded the
cases and before any of the candidate's code runs. Without it, the grader itself is broken
(runner or cases missing, an image without Python, a cases file that no longer matches the
task), and `grade` raises GraderError, which the evaluator records as a grader_error. So
does a grading directory the grader can't write. Everything after the ready line is the
candidate's: a crash, an exit, a timeout or a flood of output scores 0 with the reason.

Nothing the candidate does may hang the grader or bloat the detail the overseer reads. On
the host, output is read until the runner exits or the time limit passes, not until every
process holding the pipe is gone, so a child that escapes the process group can't stall
grading. Output past MAX_RUNNER_OUTPUT_BYTES stops the run. Failure kinds and load errors
are shown only when they are short identifiers, and at most MAX_SHOWN_FAILURE_KINDS of them.

With a container backend (`[execution] backend = "docker"`), the controller calls the
suite's `use_sandbox(backend)` and the runner runs in its own verifier container instead
(Harbor's `environment_mode = "separate"` with no network, P7): the pinned Python image,
`--network none`, and only three mounts, each read-only but the first: the grading
directory holding the copies, runner.py, and this task's cases.json. The hidden cases are
mounted only there, never into the agent's container. The result line is read from a file
outside every mount, so code in the container can't rewrite it after the fact. The
`python_bin` setting then has no effect: the image's own interpreter runs the cases.

Known limit: the candidate's code shares a process with the runner, so it can read the
cases and write a result line of its own after the ready line. The container keeps that
from reaching anything else; it does not keep a deliberately forged result out of the score.
"""

from __future__ import annotations

import json
import math
import os
import re
import select
import signal
import stat
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from hive.contracts import Grade
from hive.sandbox.docker import ContainerRun, DockerBackend, Mount
from hive.sandbox.images import PYTHON_IMAGE

RUNNER = Path(__file__).resolve().parent / "runner.py"
CASES_FILE = "cases.json"
DEFAULT_GRADE_TIMEOUT_S = 10.0
# The verifier image: stdlib Python, the same pin as the egress sidecar's.
VERIFIER_IMAGE = PYTHON_IMAGE
TIMED_OUT_DETAIL = "grading timed out"
# The runner's own output is two short lines; anything near this is the candidate writing to it.
MAX_RUNNER_OUTPUT_BYTES = 1_000_000
# A graded source file larger than this is a data dump, not a fix; it is refused, not copied.
MAX_GRADED_FILE_BYTES = 10_000_000
# The detail names at most this many failure kinds and folds the rest into one count.
MAX_SHOWN_FAILURE_KINDS = 6
# A failure kind is shown only if it looks like an exception class name. The candidate picks
# those names, so anything else (spaces, punctuation, long text) could carry arbitrary text.
_SHOWN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
UNNAMED_FAILURE = "unnamed exception"
WRONG_ANSWER = "wrong answer"
# How often the host loop checks whether the runner has exited while no output is pending.
_POLL_S = 0.05
_READ_CHUNK = 65536


class GraderError(RuntimeError):
    """The grader could not grade: its own fault, never the candidate's. Recorded as a grader_error (P8)."""


@dataclass(frozen=True)
class HiddenCases:
    """How one task is checked: which module and function to call, and on which cases."""

    entry_file: str  # relative path (POSIX) of the module whose function the cases call
    function_name: str
    cases_path: Path
    case_count: int


@dataclass(frozen=True)
class _RunnerOutput:
    stdout: str
    returncode: int | None
    timed_out: bool = False
    overflowed: bool = False


def load_cases(cases_path: Path) -> int:
    """Validate a cases.json and return how many cases it holds; ValueError names the rule broken."""
    try:
        cases = json.loads(cases_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{CASES_FILE} is not valid JSON: {error}") from error
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"{CASES_FILE} must be a non-empty list")
    for index, case in enumerate(cases):
        valid = (
            isinstance(case, dict)
            and "expected" in case
            and isinstance(case.get("args", []), list)
            and isinstance(case.get("kwargs", {}), dict)
        )
        if not valid:
            raise ValueError(f"case {index} needs 'expected', a list 'args' and a dict 'kwargs'")
    return len(cases)


def grade_timeout_setting(settings: Mapping[str, Any]) -> float:
    timeout = settings.get("grade_timeout_s", DEFAULT_GRADE_TIMEOUT_S)
    # bool is an int subclass; `grade_timeout_s = true` is a config mistake, not one second.
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"grade_timeout_s must be a positive, finite number of seconds, got {timeout!r}")
    return float(timeout)


def _kill_process_tree(process: subprocess.Popen[bytes]) -> None:
    # The runner starts its own session, so killing the group also reaches anything the
    # solution spawned in it. A child that starts a session of its own escapes this, which
    # is why the host loop never waits for the pipe to close.
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:  # already gone
            pass
    else:
        process.kill()


def _json_object(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except (json.JSONDecodeError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _check_ready(lines: list[str], output: _RunnerOutput, cases: HiddenCases) -> None:
    """Raise GraderError unless the runner's first line says it started on this task's cases."""
    ready = _json_object(lines[0]) if lines else None
    if ready is None or ready.get("ready") is not True:
        raise GraderError(f"the grading runner did not start (exit code {output.returncode})")
    if ready.get("cases") != cases.case_count:
        raise GraderError(f"the grading runner loaded {ready.get('cases')!r} cases from {cases.cases_path}, "
                          f"but the task was loaded with {cases.case_count}")  # fmt: skip


def _parse_result(lines: list[str], case_count: int) -> dict[str, Any] | None:
    """The runner's result line (the last line after the ready line), or None if missing or inconsistent."""
    if len(lines) < 2:
        return None
    outcome = _json_object(lines[-1])
    if outcome is None:
        return None
    if "error" in outcome:
        return outcome if isinstance(outcome["error"], str) else None
    passed, failures = outcome.get("passed"), outcome.get("failures")
    # Every case must be accounted for exactly once, against the suite's own count rather
    # than whatever total the runner reported, so a reward can never leave [0, 1].
    well_formed = (
        isinstance(passed, int)
        and not isinstance(passed, bool)
        and isinstance(failures, list)
        and all(isinstance(kind, str) for kind in failures)
        and passed >= 0
        and passed + len(failures) == case_count
    )
    return outcome if well_formed else None


def _shown_kind(kind: str) -> str:
    return kind if kind == WRONG_ANSWER or _SHOWN_NAME.fullmatch(kind) else UNNAMED_FAILURE


def _describe_failures(failures: list[str]) -> str:
    counts = Counter(_shown_kind(kind) for kind in failures)  # insertion-ordered: first failure first
    shown = list(counts.items())[:MAX_SHOWN_FAILURE_KINDS]
    parts = [f"{count} {kind}" for kind, count in shown]
    rest = sum(counts.values()) - sum(count for _, count in shown)
    if rest:
        parts.append(f"{rest} other")
    return ", ".join(parts)


def _shown_load_error(error: str, cases: HiddenCases) -> str:
    # The runner's own messages, or an exception class name; anything else was not written by it.
    fixed = ("solution could not be loaded", f"function {cases.function_name} not defined")
    return error if error in fixed or _SHOWN_NAME.fullmatch(error) else UNNAMED_FAILURE


def _grade_from_output(output: _RunnerOutput, cases: HiddenCases, load_label: str) -> Grade:
    """The grade the runner's output gives; GraderError when the runner never started."""
    lines = [line for line in output.stdout.splitlines() if line.strip()]
    if output.overflowed:
        return Grade(reward=0.0, detail=f"the code under test wrote more than {MAX_RUNNER_OUTPUT_BYTES} bytes "
                                        "to the grading runner's result stream")  # fmt: skip
    if output.timed_out:
        return Grade(reward=0.0, detail=TIMED_OUT_DETAIL)
    _check_ready(lines, output, cases)
    outcome = _parse_result(lines, cases.case_count)
    if outcome is None:
        return Grade(reward=0.0, detail=f"grading runner exited without a result (exit code {output.returncode})")
    if "error" in outcome:
        return Grade(reward=0.0, detail=f"{load_label} failed to load: {_shown_load_error(outcome['error'], cases)}")

    passed, failures = outcome["passed"], outcome["failures"]
    detail = f"passed {passed}/{cases.case_count} hidden cases"
    if failures:
        detail += f"; failures: {_describe_failures(failures)}"
    return Grade(reward=passed / cases.case_count, detail=detail)


def _read_graded_file(source: Path, relative: str) -> bytes | str:
    """The file's bytes, or why it can't be graded. Opened without following a final symlink."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(source, flags)
    except FileNotFoundError:
        return f"{relative} not found"
    except OSError as error:
        return f"could not read {relative}: {type(error).__name__}"
    with os.fdopen(descriptor, "rb") as handle:
        info = os.fstat(handle.fileno())
        # Checked on the open file, so a FIFO, device or directory is never read from.
        if not stat.S_ISREG(info.st_mode):
            return f"{relative} not found"
        if info.st_size > MAX_GRADED_FILE_BYTES:
            return f"{relative} is larger than {MAX_GRADED_FILE_BYTES} bytes"
        try:
            data = handle.read(MAX_GRADED_FILE_BYTES + 1)
        except OSError as error:
            return f"could not read {relative}: {type(error).__name__}"
    if len(data) > MAX_GRADED_FILE_BYTES:  # grew while being read
        return f"{relative} is larger than {MAX_GRADED_FILE_BYTES} bytes"
    return data


def copy_graded_files(workdir: Path, graded_files: Sequence[str], grading_dir: Path) -> str | None:
    """Copy each graded file from workdir into grading_dir. Returns why grading can't proceed, or None.

    A problem with the agent's file is returned (the candidate scores 0); a failure to write
    the copy is the grader's own and raises GraderError.
    """
    for relative in graded_files:
        parts = PurePosixPath(relative).parts
        # Every component is checked, so a symlinked directory can't redirect a path either.
        if any(workdir.joinpath(*parts[: depth + 1]).is_symlink() for depth in range(len(parts))):
            return f"{relative} is a symbolic link; only regular files in the working directory are graded"
        source = workdir.joinpath(*parts)
        if not source.is_file():
            return f"{relative} not found"
        data = _read_graded_file(source, relative)
        if isinstance(data, str):
            return data
        target = grading_dir.joinpath(*parts)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        except OSError as error:
            raise GraderError(f"could not write the grading copy of {relative}: {error}") from error
    return None


class HiddenCaseVerifier:
    """Runs one task's hidden cases against copies of the agent's files, on the host or in a container."""

    def __init__(self, *, timeout_s: float, python_bin: str, temp_prefix: str) -> None:
        self._timeout_s = timeout_s
        self._python_bin = python_bin
        self._temp_prefix = temp_prefix
        self._sandbox: DockerBackend | None = None

    def use_sandbox(self, sandbox: DockerBackend) -> None:
        """Run every hidden-case check in its own no-network verifier container from now on."""
        sandbox.check_image(VERIFIER_IMAGE)
        self._sandbox = sandbox

    def grade(self, workdir: Path, graded_files: Sequence[str], cases: HiddenCases, *, load_label: str) -> Grade:
        """Grade the files at `graded_files` (relative to workdir); `load_label` names them in a load error."""
        with tempfile.TemporaryDirectory(prefix=self._temp_prefix) as grading_dir:
            problem = copy_graded_files(Path(workdir), graded_files, Path(grading_dir))
            if problem is not None:
                return Grade(reward=0.0, detail=problem)
            if self._sandbox is not None:
                output = self._run_in_container(self._sandbox, cases, Path(grading_dir))
            else:
                output = self._run_on_host(cases, Path(grading_dir))
        return _grade_from_output(output, cases, load_label)

    def _run_on_host(self, cases: HiddenCases, grading_dir: Path) -> _RunnerOutput:
        entry = grading_dir / cases.entry_file
        command = [self._python_bin, "-I", str(RUNNER), str(entry), str(cases.cases_path), cases.function_name]
        # stderr is discarded: the detail reports only exception type names, and a solution's
        # stderr could be arbitrarily large.
        process = subprocess.Popen(
            command,
            cwd=grading_dir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        assert process.stdout is not None
        try:
            stdout, timed_out, overflowed = _read_until_exit(process, self._timeout_s)
        finally:
            # Reap anything the solution left behind in the runner's group, even on success.
            _kill_process_tree(process)
            process.stdout.close()
            process.wait()
        return _RunnerOutput(stdout.decode(errors="replace"), None if timed_out else process.returncode,
                             timed_out=timed_out, overflowed=overflowed)  # fmt: skip

    def _run_in_container(self, sandbox: DockerBackend, cases: HiddenCases, grading_dir: Path) -> _RunnerOutput:
        grading_dir = grading_dir.resolve()  # mounts appear at resolved paths (/var -> /private/var)
        runner, cases_path = RUNNER.resolve(), cases.cases_path.resolve()
        with tempfile.TemporaryDirectory(prefix=f"{self._temp_prefix}out-") as streams:
            run = ContainerRun(
                image=VERIFIER_IMAGE,
                argv=(VERIFIER_IMAGE.executable or "python", "-I", str(runner),
                      str(grading_dir / cases.entry_file), str(cases_path), cases.function_name),
                cwd=grading_dir,
                mounts=(Mount(grading_dir, writable=True), Mount(runner), Mount(cases_path)),
                stdout_path=Path(streams) / "stdout",
                stderr_path=Path(streams) / "stderr",
                timeout_s=self._timeout_s,
                term_grace_s=0.0,
            )  # fmt: skip
            outcome = sandbox.run_isolated(run, allow_suite_data=True)
        if outcome.launch_error is not None:
            raise outcome.launch_error  # the grader could not run at all: grader_error, never a 0
        # The backend has already read the whole stream; the cap still applies to what is graded.
        overflowed = len(outcome.stdout) > MAX_RUNNER_OUTPUT_BYTES
        stdout = b"" if overflowed else outcome.stdout
        return _RunnerOutput(stdout.decode(errors="replace"), outcome.returncode, timed_out=outcome.timed_out,
                             overflowed=overflowed)  # fmt: skip


def _read_until_exit(process: subprocess.Popen[bytes], timeout_s: float) -> tuple[bytes, bool, bool]:
    """(stdout, timed out, overflowed): read until the runner exits, the time limit or the byte cap.

    Waiting for end-of-file instead would wait on every process holding the pipe, including
    one the solution detached from the runner's process group.
    """
    assert process.stdout is not None
    descriptor = process.stdout.fileno()
    chunks: list[bytes] = []
    size = 0
    deadline = time.monotonic() + timeout_s

    def read_available(wait_s: float) -> bool | None:
        """True if a chunk was read, False if nothing was pending, None at end of file."""
        nonlocal size
        readable, _, _ = select.select([descriptor], [], [], wait_s)
        if not readable:
            return False
        chunk = os.read(descriptor, _READ_CHUNK)
        if not chunk:
            return None
        chunks.append(chunk)
        size += len(chunk)
        return True

    while True:
        if size > MAX_RUNNER_OUTPUT_BYTES:
            return b"", False, True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return b"".join(chunks), True, False
        state = read_available(min(remaining, _POLL_S))
        if state is None:
            break
        if state is False and process.poll() is not None:
            # The runner is gone. What it wrote is already in the pipe; drain it without waiting.
            while size <= MAX_RUNNER_OUTPUT_BYTES and read_available(0.0):
                pass
            break
    if size > MAX_RUNNER_OUTPUT_BYTES:
        return b"", False, True
    if process.poll() is None:
        # End of file, but the runner hasn't been reaped yet: give it the rest of the time limit.
        try:
            process.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            return b"".join(chunks), True, False
    return b"".join(chunks), False, False
