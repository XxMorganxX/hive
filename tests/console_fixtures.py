"""Run directories for the console tests, written in the shapes hive/loop.py and hive/evaluate.py write.

A RunBuilder writes one run step by step, so a test can stop it anywhere the real loop can be
caught mid-run: the seed half-scored, an overseer still proposing, a child half-evaluated,
held-out under way. Reports and outcomes go through hive.evaluate's own dataclasses, so a
change to their format breaks these fixtures rather than silently passing.
"""

from __future__ import annotations

import datetime
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from hive.contracts import Usage
from hive.evaluate import EvalReport, TaskOutcome, TrialOutcome, safe_task_dirname

T0 = datetime.datetime(2026, 12, 5, 14, 15, 2, tzinfo=datetime.UTC)
WAITING = "waiting"  # a trial with no outcome.json yet
ERRORED = None  # a trial that errored (timeout): counts 0 for selection
MODEL = {"provider": "openai", "id": "gpt-5-nano", "thinking": "low"}

Rewards = Mapping[str, Sequence[float | None | str]]


def iso(moment: datetime.datetime) -> str:
    return moment.isoformat()


def config_snapshot(name: str, **overrides: Any) -> dict[str, Any]:
    config = {
        "name": name,
        "config_path": f"/repo/experiments/{name}.toml",
        "seed_candidate": "/repo/harnesses/pi-baseline",
        "output_dir": "/repo/experience",
        "model": dict(MODEL),
        "agent_settings": {"pi_version": "0.75.3", "timeout_s": 300},
        "suite_name": "bug_fix",
        "suite_settings": {},
        "trials_per_task": 2,
        "concurrency": 4,
        "generations": 3,
        "promotion_margin": 0.05,
        "max_usd": 8.0,
        "overseer_kind": "claude_code",
        "overseer_settings": {"model": "sonnet"},
        "prices": None,
        "upstream_url": None,
        "max_model_calls_per_trial": 50,
        "attempt_evidence_generations": 2,
        "attempt_evidence_max_bytes": 50_000_000,
        "require_citations": True,
        "scopes": [],
        "execution_backend": "docker",
    }
    config.update(overrides)
    return config


class RunBuilder:
    """One run directory under `experience/<experiment>/<run_id>/`, written as the loop would."""

    def __init__(self, experience: Path, experiment: str, run_id: str, *, seed_id: str = "d8bf42183cfe7718",
                 started_at: datetime.datetime = T0, agent: str = "pi", **config: Any) -> None:  # fmt: skip
        self.experience = experience
        self.experiment = experiment
        self.run_id = run_id
        self.dir = experience / experiment / run_id
        self.dir.mkdir(parents=True)
        self.seed_id = seed_id
        self.config = config_snapshot(experiment, **config)
        self.meta: dict[str, Any] = {
            "run_id": run_id,
            "config": self.config,
            "seed_id": seed_id,
            "started_at": iso(started_at),
            "ended_at": None,
            "stopped_reason": None,
            "error": None,
            "spent_usd": 0.0,
            "model_gateway": {"key_env": "OPENAI_API_KEY"},
            "execution": {"backend": self.config["execution_backend"], "isolated": True},
            "python_version": "3.12.2",
            "platform": "macOS",
            "git_commit": "c3ed484aa0",
            "git_dirty": True,
        }
        self.rows: list[dict[str, Any]] = []
        self._write_json("run_meta.json", self.meta)
        candidate = self.dir / "candidates" / seed_id
        candidate.mkdir(parents=True)
        (candidate / "candidate.toml").write_text(f'schema_version = 1\nagent = "{agent}"\ndescription = "seed"\n')

    # --- evaluations -------------------------------------------------------------------------

    def evaluation(self, name: str, rewards: Rewards, *, candidate_id: str | None = None, report: bool = True,
                   cost_per_trial: float = 0.01, split: str = "search", parent: str = "evals") -> EvalReport | None:  # fmt: skip
        """Write trials/<task>/<n>/outcome.json for every finished trial, and report.json when `report`."""
        out_dir = self.dir / parent / name
        tasks = []
        for task_id, values in rewards.items():
            trials = []
            for number, value in enumerate(values, 1):
                trial_dir = out_dir / "trials" / safe_task_dirname(task_id) / str(number)
                trial_dir.mkdir(parents=True)
                if value == WAITING:
                    continue
                outcome = _trial(task_id, number, value, cost_per_trial)
                (trial_dir / "outcome.json").write_text(json.dumps(outcome.to_dict(), indent=2) + "\n")
                trials.append(outcome)
            tasks.append(TaskOutcome(task_id=task_id, trials=tuple(trials)))
        if not report:
            return None
        evaluated = EvalReport(candidate_id=candidate_id or self.seed_id, suite=self.config["suite_name"],
                               split=split, model=f"{MODEL['provider']}/{MODEL['id']}",
                               trials_per_task=self.config["trials_per_task"], tasks=tuple(tasks))  # fmt: skip
        (out_dir / "report.json").write_text(json.dumps(evaluated.to_dict(), indent=2) + "\n")
        return evaluated

    def proposal(self, name: str, *, rationale: str = "", cost_usd: float = 0.5, returned: bool = True) -> None:
        """overseer/<name>/: the record dir exists from the start; proposal.json only once the overseer returns."""
        record = self.dir / "overseer" / name
        (record / "workspace").mkdir(parents=True)
        if returned:
            proposal = {"candidate_dir": "/tmp/x", "archived_candidate_dir": str(record / "workspace" / "candidate"),
                        "rationale": rationale, "cost_usd": cost_usd, "error": None}  # fmt: skip
            (record / "proposal.json").write_text(json.dumps(proposal, indent=2) + "\n")

    def row(self, generation: int, *, child_id: str | None, score: float | None, promoted: bool = False,
            status: str = "evaluated", scope: str | None = None, rationale: str = "", reason: str | None = None,
            overseer_cost: float = 0.5, eval_cost: float = 0.08, citations: Sequence[str] = (),
            incumbent: tuple[str, float] | None = None) -> dict[str, Any]:  # fmt: skip
        """Append one generations.jsonl row, with the incumbent before it taken from the rows so far."""
        incumbent_id, incumbent_score = incumbent or self.incumbent()
        margin = self.config["promotion_margin"]
        if reason is None:
            bar = incumbent_score + margin
            reason = (f"promoted: child {score:.4f} > incumbent {incumbent_score:.4f} + margin {margin:.4f} = {bar:.4f}"
                      if promoted else
                      f"rejected (child does not beat the incumbent by more than the margin): child {score or 0:.4f} "
                      f"<= incumbent {incumbent_score:.4f} + margin {margin:.4f} = {bar:.4f}")  # fmt: skip
        spent = (self.rows[-1]["spent_usd"] if self.rows else 0.05) + overseer_cost + eval_cost
        row = {
            "generation": generation, "scope": scope, "overseer": self.config["overseer_kind"], "status": status,
            "child_id": child_id, "child_selection_score": score, "child_measured_mean": score,
            "incumbent_before": incumbent_id, "incumbent_score_before": incumbent_score, "promoted": promoted,
            "reason": reason, "rationale": rationale, "error": None, "overseer_cost_usd": overseer_cost,
            "eval_cost_usd": eval_cost, "spent_usd": spent, "citations": list(citations),
            "cited_task_ids": [],
        }  # fmt: skip
        self.rows.append(row)
        with (self.dir / "generations.jsonl").open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        return row

    def incumbent(self) -> tuple[str, float]:
        seed_report = json.loads((self.dir / "evals" / "gen-000" / "report.json").read_text())
        current = (self.seed_id, seed_report["selection_score"])
        for row in self.rows:
            if row["promoted"]:
                current = (row["child_id"], row["child_selection_score"])
        return current

    # --- ending ------------------------------------------------------------------------------

    def finish(self, *, stopped_reason: str = "completed", spent_usd: float | None = None,
               ended_at: datetime.datetime | None = None) -> None:  # fmt: skip
        spent = spent_usd if spent_usd is not None else (self.rows[-1]["spent_usd"] if self.rows else 0.0)
        final_id, final_score = self.incumbent()
        summary = {
            "run_dir": str(self.dir), "seed_id": self.seed_id, "final_id": final_id,
            "seed_search_score": self.incumbent_score_of_seed(), "final_search_score": final_score,
            "heldout": {"seed": None, "final": None, "skipped_reason": None}, "generations": self.rows,
            "total_cost_usd": spent, "stopped_reason": stopped_reason,
            "execution": {"backend": self.config["execution_backend"], "isolated": True},
        }  # fmt: skip
        self._write_json("summary.json", summary)
        self.meta.update(ended_at=iso(ended_at or T0 + datetime.timedelta(hours=2)),
                         stopped_reason=stopped_reason, spent_usd=spent)  # fmt: skip
        self._write_json("run_meta.json", self.meta)

    def fail(self, error: str) -> None:
        self.meta.update(ended_at=iso(T0 + datetime.timedelta(minutes=30)), error=error)
        self._write_json("run_meta.json", self.meta)

    def incumbent_score_of_seed(self) -> float:
        return json.loads((self.dir / "evals" / "gen-000" / "report.json").read_text())["selection_score"]

    def touch_all(self, moment: datetime.datetime) -> None:
        """Set every file's mtime, so a test controls how long ago the run last wrote anything."""
        stamp = moment.timestamp()
        for path in [self.dir, *self.dir.rglob("*")]:
            os.utime(path, (stamp, stamp))

    def _write_json(self, name: str, data: Mapping[str, Any]) -> None:
        (self.dir / name).write_text(json.dumps(data, indent=2) + "\n")


def write_noise(experience: Path, experiment: str, stamp: str, *, sd: float = 0.02, mde: float = 0.055,
                suggested_margin: float = 0.06, seed_id: str = "d8bf42183cfe7718", schema_version: int = 2,
                trials_per_task: int = 2, backend: str = "docker", suite: str = "bug_fix") -> Path:  # fmt: skip
    directory = experience / experiment / f"noise-{stamp}"
    directory.mkdir(parents=True)
    record = {
        "schema_version": schema_version, "experiment": experiment, "seed_id": seed_id, "model": dict(MODEL),
        "measured_at": "2026-12-02T10:00:00+00:00", "execution": {"backend": backend, "isolated": True},
        "suite": suite, "split": "search", "trials_per_task": trials_per_task, "runs": 5,
        "run_scores": [0.5, 0.52, 0.48, 0.5, 0.51], "mean": 0.502, "sd": sd, "mde": mde,
        "suggested_margin": suggested_margin, "score_step": 0.0167, "n_tasks": 30, "n_flipping_tasks": 7,
        "flip_rate": 0.23, "n_trials": 300, "n_errored": 1, "cost_usd": 0.5,
    }  # fmt: skip
    path = directory / "noise.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def _trial(task_id: str, number: int, value: float | None, cost: float) -> TrialOutcome:
    scored = value is not None
    return TrialOutcome(
        task_id=task_id, trial=number, status="scored" if scored else "errored", reward=value,
        error_class=None if scored else "timeout", detail="" if scored else "timed out after 300 s",
        usage=Usage(cost_usd=cost), wall_clock_s=1.5, trial_dir=f"trials/{safe_task_dirname(task_id)}/{number}",
    )  # fmt: skip
