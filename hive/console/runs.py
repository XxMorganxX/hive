"""The run list behind `/`: every run under the experience directory, newest first.

A plain picker so the climb has an entry point; the Runs screen in the renderings is not built.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from hive.console.store import RunFiles, experiments, number, run_ids, run_state
from hive.noise import model_label

_EPOCH = datetime.datetime.min.replace(tzinfo=datetime.UTC)


def list_runs(experience: Path, *, now: datetime.datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.datetime.now(datetime.UTC)
    runs = [RunFiles.load(experience, experiment, run_id)
            for experiment in experiments(experience) for run_id in run_ids(experience, experiment)]  # fmt: skip
    runs.sort(key=lambda run: (run.started_at or _EPOCH, run.experiment, run.run_id), reverse=True)
    return [_entry(run, now) for run in runs]


def _entry(run: RunFiles, now: datetime.datetime) -> dict[str, Any]:
    config, summary = run.config, run.summary or {}
    model = config.get("model")
    seed_score = number(summary.get("seed_search_score"))
    if seed_score is None:
        seed_score = number((run.seed_report() or {}).get("selection_score"))
    return {
        "experiment": run.experiment,
        "run_id": run.run_id,
        "started_at": run.meta.get("started_at"),
        "state": run_state(run, now),
        "suite": config.get("suite_name"),
        "overseer": config.get("overseer_kind"),
        "model": model_label(model) if isinstance(model, dict) else None,
        "generations": config.get("generations"),
        "generations_done": len({row["generation"] for row in run.rows}),
        "seed_score": seed_score,
        "final_score": number(summary.get("final_search_score")),
    }
