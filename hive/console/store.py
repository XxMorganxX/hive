"""Reading the experience store: safe names, tolerant reads, one run's files and its state.

Everything here reads files a live run may be writing. `_write_json` in hive/loop.py is a plain
write, not an atomic rename, so any JSON file can be caught half-written: a read that fails is
treated as "not there yet" and the next poll tries again (tasks/run-console.md).
"""

from __future__ import annotations

import datetime
import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hive.console.settings import STALE_AFTER_S
from hive.evaluate import OUTCOME_FILE, REPORT_FILE, TRIALS_DIR
from hive.loop import (
    EVALS_DIR,
    GENERATIONS_FILE,
    HELDOUT_DIR,
    OVERSEER_DIR,
    RUN_META_FILE,
    STOPPED_BUDGET,
    SUMMARY_FILE,
)
from hive.noise import NOISE_DIR_PREFIX

PROPOSAL_FILE = "proposal.json"
CANDIDATES_DIR = "candidates"
CANDIDATE_FILE = "candidate.toml"
SEED_EVAL = "gen-000"
NULL_SUFFIX = "-null"  # the null-control arm of experiment X is named X-null (experiments/*-null.toml)
_SAFE_NAME = re.compile(r"[A-Za-z0-9._-]+")


class ConsoleError(Exception):
    """A request the console can't answer: a bad choice, reported to the page as a 400."""


class NotFound(ConsoleError):
    """No run by that name: reported as a 404."""


# --- names and paths ------------------------------------------------------------------------------


def check_name(name: str, what: str) -> str:
    """One path segment of letters, digits, '.', '_' or '-'; never '.' or '..'."""
    if not _SAFE_NAME.fullmatch(name) or name in (".", ".."):
        raise NotFound(f"{what} {name!r} is not a valid name")
    return name


def run_path(experience: Path, experiment: str, run_id: str) -> Path:
    check_name(experiment, "experiment")
    check_name(run_id, "run id")
    root = experience.resolve()
    path = (root / experiment / run_id).resolve()
    if not path.is_relative_to(root) or not (path / RUN_META_FILE).is_file():
        raise NotFound(f"no run {experiment}/{run_id} under {experience}")
    return path


def run_ids(experience: Path, experiment: str) -> list[str]:
    """The run directories of one experiment: those holding run_meta.json, never noise-* records."""
    root = experience / experiment
    if not _SAFE_NAME.fullmatch(experiment) or not root.is_dir():
        return []
    return sorted(
        entry.name for entry in root.iterdir()
        if entry.is_dir() and not entry.name.startswith(NOISE_DIR_PREFIX) and (entry / RUN_META_FILE).is_file()
    )  # fmt: skip


def experiments(experience: Path) -> list[str]:
    if not experience.is_dir():
        return []
    return sorted(entry.name for entry in experience.iterdir() if entry.is_dir() and _SAFE_NAME.fullmatch(entry.name))


def relative(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


# --- tolerant reads -------------------------------------------------------------------------------


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Every complete JSON object line; a line still being appended is skipped."""
    try:
        text = path.read_text()
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def read_outcomes(eval_dir: Path) -> list[dict[str, Any]]:
    """Every finished trial of one evaluation: trials/<task>/<n>/outcome.json, readable ones only."""
    outcomes = []
    for path in sorted(eval_dir.glob(f"{TRIALS_DIR}/*/*/{OUTCOME_FILE}")):
        outcome = read_json(path)
        if outcome is not None and isinstance(outcome.get("task_id"), str) and isinstance(outcome.get("trial"), int):
            outcomes.append(outcome)
    return outcomes


def parse_time(text: object) -> datetime.datetime | None:
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.UTC)


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


# --- one run --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunFiles:
    """What one run has written so far, read once per request."""

    experience: Path
    experiment: str
    run_id: str
    dir: Path
    meta: dict[str, Any]
    summary: dict[str, Any] | None
    rows: list[dict[str, Any]]

    @classmethod
    def load(cls, experience: Path, experiment: str, run_id: str) -> RunFiles:
        directory = run_path(experience, experiment, run_id)
        meta = read_json(directory / RUN_META_FILE)
        if meta is None:
            # Written once before anything else and rewritten at the end; caught mid-write, retry.
            meta = {"run_id": run_id, "config": {}}
        rows = [row for row in read_jsonl(directory / GENERATIONS_FILE) if isinstance(row.get("generation"), int)]
        return cls(experience=experience.resolve(), experiment=experiment, run_id=run_id, dir=directory, meta=meta,
                   summary=read_json(directory / SUMMARY_FILE), rows=rows)  # fmt: skip

    @property
    def config(self) -> dict[str, Any]:
        config = self.meta.get("config")
        return config if isinstance(config, dict) else {}

    @property
    def is_null_arm(self) -> bool:
        return self.config.get("overseer_kind") == "null"

    @property
    def started_at(self) -> datetime.datetime | None:
        return parse_time(self.meta.get("started_at"))

    @property
    def ended(self) -> bool:
        return self.meta.get("ended_at") is not None

    def seed_report(self) -> dict[str, Any] | None:
        return read_json(self.dir / EVALS_DIR / SEED_EVAL / REPORT_FILE)

    def agent(self) -> str | None:
        seed_id = self.meta.get("seed_id")
        if not isinstance(seed_id, str) or not _SAFE_NAME.fullmatch(seed_id):
            return None
        try:
            data = tomllib.loads((self.dir / CANDIDATES_DIR / seed_id / CANDIDATE_FILE).read_text())
        except (OSError, ValueError):
            return None
        agent = data.get("agent")
        return agent if isinstance(agent, str) else None

    def last_activity(self) -> datetime.datetime | None:
        """The newest mtime among the files a run writes as it goes (not traces or workspaces)."""
        patterns = [RUN_META_FILE, GENERATIONS_FILE, SUMMARY_FILE, f"{OVERSEER_DIR}/*", f"{OVERSEER_DIR}/*/{PROPOSAL_FILE}"]
        for parent in (EVALS_DIR, HELDOUT_DIR):
            patterns += [f"{parent}/*", f"{parent}/*/{REPORT_FILE}", f"{parent}/*/{TRIALS_DIR}/*/*",
                         f"{parent}/*/{TRIALS_DIR}/*/*/{OUTCOME_FILE}"]  # fmt: skip
        newest = None
        for pattern in patterns:
            for path in self.dir.glob(pattern):
                try:
                    mtime = path.stat().st_mtime
                except OSError:
                    continue
                newest = mtime if newest is None else max(newest, mtime)
        return None if newest is None else datetime.datetime.fromtimestamp(newest, datetime.UTC)


def run_state(run: RunFiles, now: datetime.datetime) -> dict[str, Any]:
    """failed, completed, budget, ended, running or stalled, in that order of precedence (see the spec)."""
    last = run.last_activity()
    state: dict[str, Any] = {"error": None, "last_activity_at": last.isoformat() if last else None, "idle_s": None}
    error = run.meta.get("error")
    if error:
        return {**state, "kind": "failed", "label": "Failed", "error": str(error)}
    if run.summary is not None:
        reason = run.summary.get("stopped_reason") or run.meta.get("stopped_reason")
        if reason == STOPPED_BUDGET:
            return {**state, "kind": "budget", "label": "Stopped: the budget would not cover another evaluation"}
        return {**state, "kind": "completed", "label": "Completed"}
    if run.ended:
        return {**state, "kind": "ended", "label": "Ended without a summary"}
    idle = (now - last).total_seconds() if last else None
    if idle is not None and idle > STALE_AFTER_S:
        minutes = round(idle / 60)
        return {**state, "kind": "stalled", "idle_s": idle,
                "label": f"No activity for {minutes} min; the process may have been killed"}  # fmt: skip
    return {**state, "kind": "running", "label": "Running", "idle_s": idle}


LIVE_KINDS = ("running", "stalled")
