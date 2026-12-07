"""P2 and leak checks for one workspace_questions task; run through hive/suites/task_checks.py."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from hive.contracts import Task
from hive.suites.answer_matching import NO_ANSWER_DETAIL, answer_key, wrong_answers
from hive.suites.task_checks import grade_files, leak_problems, read_task_config
from hive.suites.workspace_questions.suite import (
    DEFAULT_TASKS_DIR,
    REFERENCE_FILE,
    TASK_FILES,
    THEMES,
    WorkspaceQuestionsSuite,
)

SUITE_CLASS = WorkspaceQuestionsSuite
__all__ = ["DEFAULT_TASKS_DIR", "PINNED_TO_SEARCH", "SUITE_CLASS", "TASK_FILES", "THEMES", "check"]

# Always dealt to search (hive/suites/split_dealing.py): the scripted dry-run seed in
# harnesses/scripted-workspace-questions/ names these tasks, and a seed that named a validation or
# held-out task would show it to the overseer (P7). tests/test_experiments.py checks the seed
# names no others.
PINNED_TO_SEARCH = ("incident_error_count", "upload_quota_overage")

# reference.py reads a few hundred kilobytes at most; anything slower is a bug in it.
REFERENCE_TIMEOUT_S = 30.0
# Answers no task should accept; the first that shares no text with the accepted answers is used.
WRONG_TEXT_ANSWERS = ("zzqx-not-an-answer", "qqzv-wrong", "xxkj-incorrect")
WRONG_NUMERIC_ANSWERS = ("-7193.0751", "-60887.43", "-0.00031")


def run_reference(task: Task, task_dir: Path, workdir: Path) -> tuple[str | None, str]:
    """(answer, problem): reference.py's last stdout line, run in a workdir holding only the fixtures."""
    workdir.mkdir(parents=True)
    for relative, text in task.workspace_files.items():
        target = workdir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    try:
        completed = subprocess.run(
            [sys.executable, "-I", str(task_dir / REFERENCE_FILE)],
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=REFERENCE_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return None, f"P2: {REFERENCE_FILE} did not finish within {REFERENCE_TIMEOUT_S:.0f}s"
    if completed.returncode != 0:
        tail = completed.stderr.strip().splitlines()[-1:] or ["(no stderr)"]
        return None, f"P2: {REFERENCE_FILE} exited with code {completed.returncode}: {tail[0]}"
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if not lines:
        return None, f"P2: {REFERENCE_FILE} printed nothing; it must print the answer as its last line"
    return lines[-1].strip(), ""


def check(suite: WorkspaceQuestionsSuite, task: Task, task_dir: Path, scratch: Path) -> list[str]:
    problems = []
    config = read_task_config(task_dir)
    key = answer_key(config["answers"], config["numeric"])
    secrets = [answer for answer in key.accepted]

    answer, problem = run_reference(task, task_dir, scratch / "reference")
    if answer is None:
        problems.append(problem)
    else:
        graded = grade_files(suite, task, {}, scratch / "graded-reference", final_text=f"ANSWER: {answer}")
        if graded.reward != 1.0:
            problems.append(f"P2: the answer {REFERENCE_FILE} computes from the fixtures, {answer!r}, must score 1.0 "
                            f"against task.toml's answers, got {graded.reward:.3f}")  # fmt: skip

    candidates = wrong_answers(key, WRONG_NUMERIC_ANSWERS if key.numeric else WRONG_TEXT_ANSWERS)
    if not candidates:
        problems.append("P2: could not build a wrong answer that shares no text with the accepted answers")
    else:
        graded = grade_files(suite, task, {}, scratch / "wrong", final_text=f"ANSWER: {candidates[0]}")
        if graded.reward != 0.0:
            problems.append(f"P2: a wrong answer must score 0, got {graded.reward:.3f}")
        problems.extend(leak_problems("a wrong answer", graded, secrets))

    graded = grade_files(suite, task, {}, scratch / "silent", final_text="I could not find it.")
    if graded.reward != 0.0 or graded.detail != NO_ANSWER_DETAIL:
        problems.append(f"P2: a reply with no answer line must score 0, got {graded.reward:.3f} ({graded.detail})")
    return problems
