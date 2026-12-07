"""Pairing an overseer arm with its null-control arm (P9), for the climb chart.

The two arms are separate runs of near-identical configs: experiment X and X-null
(experiments/*-null.toml). A null run is a usable partner when it scored the same seed on the
same suite, model and trials per task, the settings that decide what a score means. Among those
the default is the one that started closest in time to the overseer run; the page offers the
rest. A null run opened on its own gets no partner line, only links to its overseer arm's runs.
"""

from __future__ import annotations

import datetime
from typing import Any

from hive.console.store import NULL_SUFFIX, ConsoleError, RunFiles, number, run_ids, run_state
from hive.loop import STATUS_EVALUATED

# The config fields that must agree for two runs' scores to be compared.
MATCHED_SETTINGS = ("suite_name", "model", "trials_per_task")


def partner_experiment(run: RunFiles) -> str | None:
    if not run.is_null_arm:
        return run.experiment + NULL_SUFFIX
    if run.experiment.endswith(NULL_SUFFIX):
        return run.experiment.removesuffix(NULL_SUFFIX)
    return None


def comparable(a: RunFiles, b: RunFiles) -> bool:
    return a.meta.get("seed_id") == b.meta.get("seed_id") and all(
        a.config.get(name) == b.config.get(name) for name in MATCHED_SETTINGS
    )


def candidates(run: RunFiles) -> list[RunFiles]:
    """The opposite arm's comparable runs, closest start time first."""
    experiment = partner_experiment(run)
    if experiment is None:
        return []
    found = []
    for run_id in run_ids(run.experience, experiment):
        other = RunFiles.load(run.experience, experiment, run_id)
        if other.is_null_arm != run.is_null_arm and comparable(run, other):
            found.append(other)
    start = run.started_at

    def distance(other: RunFiles) -> tuple[float, str]:
        if start is None or other.started_at is None:
            return (float("inf"), other.run_id)
        return (abs((other.started_at - start).total_seconds()), other.run_id)

    return sorted(found, key=distance)


def pairing(run: RunFiles, chosen_id: str | None, now: datetime.datetime) -> dict[str, Any]:
    """The `null` part of the climb view: who the partner is, who else could be, and its scores."""
    found = candidates(run)
    listed = [{"experiment": other.experiment, "run_id": other.run_id, "started_at": other.meta.get("started_at"),
               "state": run_state(other, now)} for other in found]  # fmt: skip
    experiment = partner_experiment(run)
    if run.is_null_arm:
        note = None if found else (f"No comparable overseer-arm run under {experiment}/." if experiment else
                                   "This null-control run's experiment name does not end in -null, so its "
                                   "overseer arm can't be found.")  # fmt: skip
        return {"role": "null", "experiment": experiment, "candidates": listed, "chosen": None, "note": note}

    chosen = None
    if chosen_id is not None:
        chosen = next((other for other in found if other.run_id == chosen_id), None)
        if chosen is None:
            names = ", ".join(other.run_id for other in found) or "none"
            raise ConsoleError(f"{chosen_id!r} is not a comparable null-control run under {experiment}/ "
                               f"(same seed, suite, model and trials per task); comparable runs: {names}")  # fmt: skip
    elif found:
        chosen = found[0]
    note = None if found else (f"No comparable null-control run under {experiment}/: none scored the same seed "
                               "on the same suite, model and trials per task.")  # fmt: skip
    return {"role": "overseer", "experiment": experiment, "candidates": listed,
            "chosen": None if chosen is None else null_series(chosen), "note": note}  # fmt: skip


def null_series(run: RunFiles) -> dict[str, Any]:
    """The null arm's seed score and, per finished generation, what re-scoring the harness gave.

    With scopes a generation has several children; the best scored one is plotted, as that is the
    one selection would have promoted. A promotion in the null arm is one chance alone produced.
    """
    report = run.seed_report() or {}
    by_generation: dict[int, list[dict[str, Any]]] = {}
    for row in run.rows:
        by_generation.setdefault(row["generation"], []).append(row)
    points = []
    for generation in sorted(by_generation):
        rows = by_generation[generation]
        scores = [number(row.get("child_selection_score")) for row in rows if row.get("status") == STATUS_EVALUATED]
        scores = [score for score in scores if score is not None]
        points.append({"generation": generation, "score": max(scores) if scores else None,
                       "promoted": any(row.get("promoted") is True for row in rows)})  # fmt: skip
    return {"experiment": run.experiment, "run_id": run.run_id, "started_at": run.meta.get("started_at"),
            "seed_score": number(report.get("selection_score")), "points": points}  # fmt: skip
