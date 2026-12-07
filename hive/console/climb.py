"""The One run screen's data ("the climb"): one run directory turned into the JSON the page renders.

Everything is derived from files the run already writes (tasks/run-console.md: the console has
no data model of its own). The parts, in the order the page shows them:

    state, settings      run_meta.json (+ summary.json, file mtimes for "stalled")
    seed, incumbent      evals/gen-000/report.json and generations.jsonl
    proposals            generations.jsonl, one row per proposal, plus the bar each had to clear
    live                 the newest generation without rows: its overseer records and evaluations
    evaluation           the live (or latest) evaluation, trial by trial, from outcome.json files
    budget               rows' overseer costs + every outcome.json's cost (run_meta once ended)
    noise                the newest matching noise.json under either arm's experiment directory
    null                 the null-control partner (hive/console/pairing.py)
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from hive.console.pairing import pairing, partner_experiment
from hive.console.settings import POLL_INTERVAL_S, SUMMARY_MAX_CHARS
from hive.console.store import (
    LIVE_KINDS,
    PROPOSAL_FILE,
    SEED_EVAL,
    RunFiles,
    number,
    read_json,
    read_outcomes,
    relative,
    run_state,
)
from hive.evaluate import REPORT_FILE, TRIALS_DIR
from hive.loop import (
    EVALS_DIR,
    HELDOUT_DIR,
    OVERSEER_DIR,
    STATUS_DUPLICATE,
    STATUS_EVALUATED,
    STATUS_INVALID,
    STATUS_NO_PROPOSAL,
    STATUS_OVER_BUDGET,
    STATUS_UNCHANGED,
    STATUS_UNJUSTIFIED,
)
from hive.noise import find_noise_record_in, model_label

_FULL_MARKS = 1.0 - 1e-9
_NOT_SCORED = {
    STATUS_NO_PROPOSAL: "Not scored: no proposal",
    STATUS_INVALID: "Not scored: invalid child",
    STATUS_UNCHANGED: "Not scored: unchanged from the incumbent",
    STATUS_DUPLICATE: "Not scored: same as an earlier child",
    STATUS_UNJUSTIFIED: "Not scored: cites no evidence",
    STATUS_OVER_BUDGET: "Not scored: over budget",
}
HELDOUT_LABELS = {"seed": "Held-out: the seed", "final": "Held-out: the final incumbent"}


def build_climb(experience: Path, experiment: str, run_id: str, *, null: str | None = None,
                now: datetime.datetime | None = None) -> dict[str, Any]:  # fmt: skip
    now = now or datetime.datetime.now(datetime.UTC)
    run = RunFiles.load(experience, experiment, run_id)
    config = run.config
    seed_report = run.seed_report()
    task_ids = [task["task_id"] for task in (seed_report or {}).get("tasks", []) if isinstance(task, dict)]
    state = run_state(run, now)
    live = _live(run, seed_report) if state["kind"] in LIVE_KINDS else None
    if live is not None and state["kind"] == "running":
        state["label"] = live["label"]
    model = config.get("model")
    return {
        "experiment": experiment,
        "run_id": run_id,
        "run_dir": relative(run.dir, run.experience),
        "experience_dir": str(run.experience),
        "started_at": run.meta.get("started_at"),
        "ended_at": run.meta.get("ended_at"),
        "state": state,
        "arm": "null" if run.is_null_arm else "overseer",
        "settings": {
            "config_path": config.get("config_path"),
            "model": model_label(model) if isinstance(model, dict) else None,
            "agent": run.agent(),
            "agent_settings": config.get("agent_settings") or {},
            "suite": config.get("suite_name"),
            "search_tasks": len(task_ids) if seed_report else None,
            "trials_per_task": config.get("trials_per_task"),
            "generations": config.get("generations"),
            "promotion_margin": number(config.get("promotion_margin")),
            "max_usd": number(config.get("max_usd")),
            "overseer": config.get("overseer_kind"),
            "overseer_settings": config.get("overseer_settings") or {},
            "scopes": config.get("scopes") or [],
            "execution": run.meta.get("execution"),
            "git_commit": run.meta.get("git_commit"),
            "git_dirty": run.meta.get("git_dirty"),
        },
        "seed": {
            "candidate_id": run.meta.get("seed_id"),
            "score": number((seed_report or {}).get("selection_score")),
            "measured_mean": number((seed_report or {}).get("measured_mean")),
        },
        "proposals": [_proposal(row, number(config.get("promotion_margin")) or 0.0) for row in run.rows],
        "incumbent": _incumbent_steps(run, seed_report),
        "live": live,
        "evaluation": _evaluation_tile(run, live, task_ids),
        "budget": _budget(run, live),
        "noise": _noise(run),
        "null": pairing(run, null, now),
        "poll_interval_s": POLL_INTERVAL_S,
    }


# --- proposals and the incumbent ------------------------------------------------------------------


def _proposal(row: dict[str, Any], margin: float) -> dict[str, Any]:
    generation, scope, status = row["generation"], row.get("scope"), row.get("status")
    incumbent_score = number(row.get("incumbent_score_before"))
    name = _record_name(generation, scope)
    evaluated = status == STATUS_EVALUATED
    rationale = row.get("rationale") or ""
    return {
        "generation": generation,
        "scope": scope,
        "status": status,
        "child_id": row.get("child_id"),
        "score": number(row.get("child_selection_score")) if evaluated or status == STATUS_DUPLICATE else None,
        "measured_mean": number(row.get("child_measured_mean")),
        "incumbent_before": row.get("incumbent_before"),
        "incumbent_score_before": incumbent_score,
        "bar": None if incumbent_score is None else incumbent_score + margin,
        "promoted": row.get("promoted") is True,
        "decision": _decision(row),
        "reason": row.get("reason") or "",
        "rationale": rationale,
        "summary": _summary(rationale),
        "error": row.get("error"),
        "overseer_cost_usd": number(row.get("overseer_cost_usd")) or 0.0,
        "eval_cost_usd": number(row.get("eval_cost_usd")) or 0.0,
        "citations": [c for c in row.get("citations") or [] if isinstance(c, str)],
        "cited_task_ids": [t for t in row.get("cited_task_ids") or [] if isinstance(t, str)],
        "record_dir": f"{OVERSEER_DIR}/{name}",
        "eval_dir": f"{EVALS_DIR}/{name}" if evaluated else None,
    }


def _decision(row: dict[str, Any]) -> dict[str, str]:
    status = row.get("status")
    if row.get("promoted") is True:
        return {"kind": "promoted", "label": "Promoted"}
    if status != STATUS_EVALUATED:
        return {"kind": "not_scored", "label": _NOT_SCORED.get(status, f"Not scored: {status}")}
    reason = row.get("reason") or ""
    if reason.startswith("not promoted: it cleared the bar"):
        return {"kind": "rejected", "label": "Cleared the bar, but another child won"}
    under = "does not beat the incumbent" in reason
    below_seed = "scores below the seed" in reason
    if under and below_seed:
        return {"kind": "rejected", "label": "Rejected, under the bar and below the seed"}
    if below_seed:
        return {"kind": "rejected", "label": "Rejected, below the seed"}
    return {"kind": "rejected", "label": "Rejected, under the bar"}


def _summary(rationale: str) -> str:
    """The first line of prose: headings ("## Observed") and blank lines are skipped."""
    for line in rationale.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            text = text.lstrip("-* ").strip()
            return text if len(text) <= SUMMARY_MAX_CHARS else text[: SUMMARY_MAX_CHARS - 1].rstrip() + "…"
    return ""


def _incumbent_steps(run: RunFiles, seed_report: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The incumbent after the seed and after each finished generation; it moves only at a promotion."""
    seed_score = number((seed_report or {}).get("selection_score"))
    if seed_score is None:
        return []
    current = {"generation": 0, "candidate_id": run.meta.get("seed_id"), "score": seed_score}
    steps = [current]
    for generation in sorted({row["generation"] for row in run.rows}):
        promoted = [row for row in run.rows if row["generation"] == generation and row.get("promoted") is True]
        if promoted and number(promoted[0].get("child_selection_score")) is not None:
            current = {"generation": generation, "candidate_id": promoted[0].get("child_id"),
                       "score": number(promoted[0]["child_selection_score"])}  # fmt: skip
        steps.append({**current, "generation": generation})
    return steps


# --- the live phase -------------------------------------------------------------------------------


def _record_name(generation: int, scope: str | None) -> str:
    # The loop's own naming (hive/loop.py, _record_name), repeated because it is private there.
    return f"gen-{generation:03d}" if scope is None else f"gen-{generation:03d}-{scope}"


def _live(run: RunFiles, seed_report: dict[str, Any] | None) -> dict[str, Any]:
    """Where a running (or stalled) run is: seed, starting, proposing, proposed, evaluating, deciding or heldout."""
    generations = run.config.get("generations") or 0
    if seed_report is None:
        return {"phase": "seed", "generation": 0, "label": "Running: scoring the seed",
                "eval_dir": f"{EVALS_DIR}/{SEED_EVAL}", "proposals": []}  # fmt: skip
    heldout = run.dir / HELDOUT_DIR
    generation = max((row["generation"] for row in run.rows), default=0) + 1
    if heldout.is_dir() or generation > generations:
        pending = [d for d in sorted(heldout.glob("*")) if d.is_dir() and not (d / REPORT_FILE).is_file()]
        eval_dir = relative(pending[0], run.dir) if pending else None
        return {"phase": "heldout", "generation": None, "label": "Running: held-out scoring", "eval_dir": eval_dir,
                "proposals": []}  # fmt: skip

    scopes = run.config.get("scopes") or [None]
    names = [_record_name(generation, scope) for scope in scopes]
    records = [(scope, run.dir / OVERSEER_DIR / name) for scope, name in zip(scopes, names)]
    records = [(scope, path) for scope, path in records if path.is_dir()]
    evals = [run.dir / EVALS_DIR / name for name in names if (run.dir / EVALS_DIR / name).is_dir()]
    proposals = []
    for scope, path in records:
        proposal = read_json(path / PROPOSAL_FILE)
        if proposal is not None:
            proposals.append({"scope": scope, "summary": _summary(proposal.get("rationale") or ""),
                              "cost_usd": number(proposal.get("cost_usd")) or 0.0,
                              "record_dir": relative(path, run.dir)})  # fmt: skip
    pending_evals = [path for path in evals if not (path / REPORT_FILE).is_file()]
    prefix = f"Running, generation {generation} of {generations}"
    live = {"generation": generation, "proposals": proposals, "eval_dir": None}
    if pending_evals:
        return {**live, "phase": "evaluating", "label": f"{prefix}: evaluating the child",
                "eval_dir": relative(pending_evals[0], run.dir)}  # fmt: skip
    if any(not (path / PROPOSAL_FILE).is_file() for _, path in records):
        return {**live, "phase": "proposing", "label": f"{prefix}: the overseer is proposing"}
    if evals:
        report = read_json(evals[-1] / REPORT_FILE) or {}
        return {**live, "phase": "deciding", "label": f"{prefix}: deciding",
                "score": number(report.get("selection_score")), "eval_dir": relative(evals[-1], run.dir)}  # fmt: skip
    if records:
        return {**live, "phase": "proposed", "label": f"{prefix}: checking the proposal"}
    return {**live, "phase": "starting", "label": f"{prefix}: starting"}


# --- the evaluation tile --------------------------------------------------------------------------


def _evaluation_tile(run: RunFiles, live: dict[str, Any] | None, seed_task_ids: list[str]) -> dict[str, Any] | None:
    live_dir = (live or {}).get("eval_dir")
    pending = live_dir is not None and not (run.dir / live_dir / REPORT_FILE).is_file()
    eval_dir = live_dir or _latest_evaluation(run)
    if eval_dir is None:
        return None
    path = run.dir / eval_dir
    trials_per_task = run.config.get("trials_per_task") or 1
    report = read_json(path / REPORT_FILE)
    if report is not None and isinstance(report.get("tasks"), list):
        trials_per_task = report.get("trials_per_task") or trials_per_task
        outcomes = [trial for task in report["tasks"] for trial in task.get("trials", [])]
        task_ids = [task["task_id"] for task in report["tasks"]]
    else:
        outcomes = read_outcomes(path)
        task_ids = seed_task_ids if eval_dir.startswith(EVALS_DIR + "/") and seed_task_ids else _task_ids_in(path, outcomes)
    by_key = {(o["task_id"], o["trial"]): o for o in outcomes}
    cells = []
    for task_id in task_ids:
        for trial in range(1, trials_per_task + 1):
            outcome = by_key.get((task_id, trial))
            if outcome is None:
                cells.append({"task_id": task_id, "trial": trial, "state": "waiting", "reward": None, "detail": "",
                              "error_class": None})  # fmt: skip
                continue
            errored = outcome.get("status") != "scored"
            cells.append({"task_id": task_id, "trial": trial, "state": "errored" if errored else "scored",
                          "reward": None if errored else number(outcome.get("reward")),
                          "detail": outcome.get("detail") or "", "error_class": outcome.get("error_class")})  # fmt: skip
    done = [cell for cell in cells if cell["state"] != "waiting"]
    rewards = [cell["reward"] or 0.0 for cell in done]  # errored counts 0, as selection counts it (P8)
    scored = [cell["reward"] or 0.0 for cell in done if cell["state"] == "scored"]
    return {
        "eval_dir": eval_dir,
        "title": _evaluation_title(eval_dir),
        "live": pending,
        "task_ids": task_ids,
        "trials_per_task": trials_per_task,
        "cells": cells,
        "done": len(done),
        "expected": len(cells),
        "mean_so_far": sum(rewards) / len(rewards) if rewards else None,
        "counts": {
            "full": sum(1 for r in scored if r >= _FULL_MARKS),
            "partial": sum(1 for r in scored if 0 < r < _FULL_MARKS),
            "zero": sum(1 for r in scored if r <= 0),
            "errored": sum(1 for cell in done if cell["state"] == "errored"),
            "waiting": len(cells) - len(done),
        },
    }


def _latest_evaluation(run: RunFiles) -> str | None:
    def order(path: Path) -> tuple[int, str]:
        digits = path.name.removeprefix("gen-")[:3]
        return (int(digits) if digits.isdigit() else -1, path.name)

    evals = sorted((p for p in (run.dir / EVALS_DIR).glob("gen-*") if p.is_dir()), key=order)
    with_trials = [path for path in evals if (path / REPORT_FILE).is_file() or (path / TRIALS_DIR).is_dir()]
    return relative(with_trials[-1], run.dir) if with_trials else None


def _task_ids_in(eval_dir: Path, outcomes: list[dict[str, Any]]) -> list[str]:
    """Task ids from the outcomes, plus a directory name for any task with no finished trial yet."""
    known = {o.get("trial_dir", "").split("/")[1]: o["task_id"] for o in outcomes if o.get("trial_dir", "").count("/") >= 2}
    names = sorted(p.name for p in (eval_dir / TRIALS_DIR).glob("*") if p.is_dir())
    return [known.get(name, name) for name in names]


def _evaluation_title(eval_dir: str) -> str:
    parent, _, name = eval_dir.partition("/")
    if parent == HELDOUT_DIR:
        return HELDOUT_LABELS.get(name, f"Held-out: {name}")
    if name == SEED_EVAL:
        return "The seed"
    generation, _, scope = name.removeprefix("gen-").partition("-")
    label = f"Generation {int(generation)} child" if generation.isdigit() else name
    return f"{label} ({scope})" if scope else label


# --- budget and noise -----------------------------------------------------------------------------


def _budget(run: RunFiles, live: dict[str, Any] | None) -> dict[str, Any]:
    in_flight = (live or {}).get("proposals") or []
    in_flight_records = 0
    if live is not None and live.get("generation"):
        scopes = run.config.get("scopes") or [None]
        in_flight_records = sum(1 for scope in scopes
                                if (run.dir / OVERSEER_DIR / _record_name(live["generation"], scope)).is_dir())  # fmt: skip
    overseer = sum(number(row.get("overseer_cost_usd")) or 0.0 for row in run.rows)
    overseer += sum(proposal["cost_usd"] for proposal in in_flight)
    outcomes = [o for parent in (EVALS_DIR, HELDOUT_DIR)
                for path in sorted((run.dir / parent).glob("*")) if path.is_dir()
                for o in read_outcomes(path)]  # fmt: skip
    trial_cost = sum(number((o.get("usage") or {}).get("cost_usd")) or 0.0 for o in outcomes)
    recorded = number(run.meta.get("spent_usd"))
    if run.ended and recorded is not None:
        spent, evaluation = recorded, max(recorded - overseer, 0.0)
    else:
        spent, evaluation = overseer + trial_cost, trial_cost
    return {
        "spent_usd": spent,
        "cap_usd": number(run.config.get("max_usd")),
        "overseer_usd": overseer,
        "evaluation_usd": evaluation,
        "n_proposals": len(run.rows) + in_flight_records,
        "n_trials": len(outcomes),
        "overseer_kind": run.config.get("overseer_kind"),
        "gateway": run.meta.get("model_gateway") is not None,
    }


def _noise(run: RunFiles) -> dict[str, Any]:
    """The newest noise record either arm's experiment holds, matched as `hive run` matches it."""
    config = run.config
    model, suite, trials = config.get("model"), config.get("suite_name"), config.get("trials_per_task")
    experiments = [run.experiment] + [name for name in [partner_experiment(run)] if name]
    found = []
    if isinstance(model, dict) and isinstance(suite, str) and isinstance(trials, int):
        for experiment in experiments:
            match = find_noise_record_in(run.experience / experiment, suite=suite, model=model, trials_per_task=trials)
            if match is not None:
                found.append(match)
    looked_in = ", ".join(f"{name}/" for name in experiments)
    if not found:
        return {"found": False, "looked_in": looked_in}
    path, record = max(found, key=lambda match: match[0].parent.name)  # noise-<UTC timestamp>: newest last
    margin = number(config.get("promotion_margin"))
    suggested = number(record.get("suggested_margin"))
    notes = []
    if record.get("seed_id") != run.meta.get("seed_id"):
        notes.append(f"It measured seed {record.get('seed_id')}, not this run's seed {run.meta.get('seed_id')}.")
    measured_on = (record.get("execution") or {}).get("backend")
    if measured_on != config.get("execution_backend"):
        notes.append(f"It was measured on the {measured_on or 'unrecorded'} backend; this run used "
                     f"{config.get('execution_backend')}.")  # fmt: skip
    return {
        "found": True,
        "looked_in": looked_in,
        "path": relative(path, run.experience),
        "measured_at": record.get("measured_at"),
        "runs": record.get("runs"),
        "sd": number(record.get("sd")),
        "mde": number(record.get("mde")),
        "suggested_margin": suggested,
        "n_flipping_tasks": record.get("n_flipping_tasks"),
        "n_tasks": record.get("n_tasks"),
        "margin": margin,
        "covered": None if margin is None or suggested is None else margin >= suggested - 1e-12,
        "notes": notes,
    }
