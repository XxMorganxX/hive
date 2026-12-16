"""The noise floor (P1): how far one candidate's search score moves on identical reruns.

`hive noise CONFIG --runs N` evaluates the unchanged seed N times on the search split, through
the same `evaluate` path, gateway and execution backend as `hive eval`, and writes one record,
noise.json, next to the N evaluations:

    <output_dir>/<experiment name>/noise-<UTC timestamp>/
      noise.json                 the record below
      runs/run-01/ ... run-NN/   one evaluation each: report.json + trials/<task>/<n>/

The record holds the selection score of every run, their mean, the sample standard deviation
(sd), the minimum detectable effect (MDE), the suggested margin (the MDE floored at one score
step, below), the per-task flip rate and spread, the total cost, the score-affecting settings
and where the trials ran. It is evidence, not configuration: the experiment toml stays the
single source of `promotion_margin`, and the author sets it from the suggested margin by hand.

The MDE is defined for the comparison selection actually makes, one child evaluation against
one incumbent evaluation (hive.selection.decide). Each score has sd `sd`, so their difference
from noise alone has sd `sqrt(2) * sd`, and

    MDE = z * sqrt(2) * sd,   z = Z_TWO_SIDED_95 (1.96)

is the smallest difference that pure noise exceeds, in either direction, only 5% of the time.
Selection promotes only on a gain, so a child no better than the incumbent clears a margin of
the MDE about 2.5% of the time: the two-sided z is the conservative choice. Its limits:
- It is a significance threshold, not a power calculation: a real gain of exactly the MDE
  clears it only about half the time.
- It covers one comparison. A loop makes one per generation and keeps the best, so its running
  maximum still rises by chance (the winner's curse); the null-overseer arm measures that.
- N runs give a rough sd. Under a normal approximation its relative standard error is about
  1 / sqrt(2 (N - 1)): 50% at N = 3, 35% at N = 5, 24% at N = 10. The record states it.
- It treats the seed's sd as every candidate's. A child that is flakier than the seed has a
  wider spread than this measures.

The margin floor. The suggested promotion_margin is the MDE floored at one score step:

    suggested_margin = max(MDE, step),   step = 1 / (search tasks x trials per task)

One step is how far selection_score moves when a single trial goes from reward 0 to reward 1.
A few runs of a real model can all land on the same score by chance, giving sd 0 and MDE 0,
and a margin of 0 lets any gain at all promote. That a re-run can flip one trial is never ruled
out by a handful of identical scores, so the suggestion never goes below what one flip moves.
The raw sd and MDE stay in the record as measured; the floored value is its own field, and it
is what `hive run` compares the configured margin against.

Fractional rewards (a share of hidden tests passed, partial credit): one trial can move the
score by less than a step. The floor stays one whole step anyway. It bounds what noise could
do, not the smallest real gain, and a trial of a partial-credit suite can still swing from 0 to
1 between re-runs. The cost is that a real gain worth less than one trial's full reward can't
clear the suggested margin; more trials per task shrink the step. The alternative, flooring at
the smallest reward difference observed, was rejected: suites don't declare their reward
granularity, and on a partial-credit suite that difference can be arbitrarily small, which
brings the margin-of-0 problem back.

A task flips when its trials do not all have the same reward, across every trial of every run.
An errored trial counts as reward 0 there, as it does for selection (P8). The flip rate is the
share of tasks that flip: a high one says more trials per task (k) would steady the score.

The N runs share the experiment's `max_usd` cap, as one `hive run` would (P12), under the
loop's rule: never start an evaluation expected to push the spend past the cap. The next run is
priced as the dearest run so far. When the next run would not fit, `hive noise` stops cleanly
and records the runs it finished, with `runs_requested` and `stopped_reason` "budget" (the
loop's own stop reason) next to `runs`. Fewer finished runs than MIN_RUNS give no usable sd, so
that case writes no noise.json and is an error naming how many runs completed.

The record also keeps `score_settings`: the agent settings (a timeout, for one), the suite
settings and the per-trial model-call limit, as the resolved config holds them. Each can turn a
pass into a timeout or an error, so each changes the scores being measured.

`hive run` looks for a record with `find_noise_record` and warns (never fails) when none matches
the experiment's suite, model, thinking level and trials per task, when the configured margin is
below the record's suggested (floored) margin, or when the record measured another seed, ran on
another execution backend or under other score settings. A record that can't be read, is of
another schema version or has no usable MDE or suggested margin matches nothing, so it can
never silence the warning. Version 1 records predate the floor and the score settings, so they
match nothing. Records are looked up in, and written to, the one directory `experiment_dir`
names, so the rule lives in one place.
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from hive.candidate import Candidate, CandidateError
from hive.config import ExperimentConfig, snapshot
from hive.evaluate import EvalReport
from hive.loop import STOPPED_BUDGET, STOPPED_COMPLETED

NOISE_FILE = "noise.json"
NOISE_DIR_PREFIX = "noise-"
RUNS_DIR = "runs"
NOISE_SPLIT = "search"  # selection compares search scores, so that is the split whose noise matters
# 2: the floored suggested_margin, score_settings, runs_requested and stopped_reason.
RECORD_SCHEMA_VERSION = 2
STOP_REASONS = (STOPPED_COMPLETED, STOPPED_BUDGET)
# The resolved config fields that change what a trial scores, recorded and compared by `hive run`.
SCORE_SETTINGS = ("agent_settings", "suite_settings", "max_model_calls_per_trial")

# The sample sd needs two runs, and with two it rests on a single difference; three is the
# fewest that give it any footing at all. More is better (see the module docstring).
MIN_RUNS = 3
# What the warning suggests: at 5 runs the sd's relative error is about 35%, a usable first look.
SUGGESTED_RUNS = 5
# The two-sided 95% point of the standard normal: the 0.975 quantile.
Z_TWO_SIDED_95 = 1.959963984540054

MDE_METHOD = (
    "MDE = z * sqrt(2) * sd, z = 1.96 (two-sided 95%), sd = the sample standard deviation of the run "
    "scores. It is the smallest difference between one child evaluation and one incumbent evaluation that "
    "noise alone exceeds, in either direction, only 5% of the time; selection promotes only on a gain, so a "
    "child no better than the incumbent clears it about 2.5% of the time. Limits: a real gain of exactly the MDE is detected about half "
    "the time; it covers one comparison, not a loop's many (the null arm measures those); it assumes every "
    "candidate is as noisy as the seed; and sd from few runs is rough (relative error about "
    "1/sqrt(2(N-1)), recorded as sd_relative_error)."
)

MARGIN_RULE = (
    "suggested_margin = max(mde, score_step), score_step = 1 / (search tasks x trials per task): the move in "
    "selection_score when one trial goes from reward 0 to 1. A few runs can share one score by chance (sd 0, "
    "mde 0), and a margin of 0 lets any gain promote, so the suggestion is never below one flip. The floor stays "
    "one whole step for suites with fractional rewards too, where a trial can move the score by less: it bounds "
    "what noise could do, and a partial-credit trial can still swing from 0 to 1 between re-runs. sd and mde "
    "are kept as measured."
)


class NoiseError(Exception):
    """The noise measurement can't be made or recorded as asked."""


def minimum_detectable_effect(sd: float) -> float:
    """z * sqrt(2) * sd: the noise threshold for one child-vs-incumbent comparison."""
    return Z_TWO_SIDED_95 * math.sqrt(2) * sd


def score_step(*, n_tasks: int, trials_per_task: int) -> float:
    """How far selection_score moves when one trial goes from reward 0 to reward 1."""
    return 1 / (n_tasks * trials_per_task)


def suggested_margin(*, mde: float, step: float) -> float:
    """The margin to suggest: the MDE, never below one score step (MARGIN_RULE)."""
    return max(mde, step)


def sd_relative_error(runs: int) -> float:
    """About how far off a sample sd from `runs` runs is, as a fraction (normal approximation)."""
    return 1 / math.sqrt(2 * (runs - 1))


def check_noise_arguments(*, runs: int, trials_per_task: int) -> None:
    """Refuse a measurement that could not give a usable sd, before anything runs."""
    if runs < MIN_RUNS:
        raise NoiseError(
            f"--runs must be at least {MIN_RUNS}, got {runs}: the sd of N runs needs N >= 2, "
            f"and with 2 it rests on a single difference"
        )
    if trials_per_task < 1:
        raise NoiseError(f"--trials must be at least 1, got {trials_per_task}")


def next_run_fits(run_costs: Sequence[float], *, max_usd: float) -> bool:
    """Whether one more evaluation fits under the experiment's cap (P12), the loop's rule.

    The test is the loop's `_fits`: nothing spent at or past the cap, and the spend so far plus
    the expected cost of the next evaluation within it. The loop prices an evaluation from the
    seed's first evaluation; here every run is that same evaluation, so the next one is priced
    as the dearest run so far, which errs toward stopping when runs cost different amounts.
    The first run has no price yet and always starts, as the seed's calibrating evaluation does
    in `hive run`.
    """
    spent = sum(run_costs)
    expected = max(run_costs, default=0.0)
    return spent < max_usd and spent + expected <= max_usd


def summarize(reports: Sequence[EvalReport]) -> dict[str, Any]:
    """The statistics of N evaluations of one candidate on one split."""
    if len(reports) < MIN_RUNS:
        raise NoiseError(f"a noise floor needs at least {MIN_RUNS} runs, got {len(reports)}")
    first = reports[0]
    for field in ("candidate_id", "suite", "split", "model", "trials_per_task"):
        values = {getattr(report, field) for report in reports}
        if len(values) != 1:
            raise NoiseError(f"the runs differ in {field}: {sorted(map(str, values))}")
    task_ids = [task.task_id for task in first.tasks]
    if any([task.task_id for task in report.tasks] != task_ids for report in reports):
        raise NoiseError("the runs scored different tasks")
    if not task_ids or first.trials_per_task < 1:
        raise NoiseError("the runs scored no tasks, so there is no score to measure the noise of")

    scores = [report.selection_score for report in reports]
    sd = statistics.stdev(scores)
    mde = minimum_detectable_effect(sd)
    step = score_step(n_tasks=len(task_ids), trials_per_task=first.trials_per_task)
    tasks = []
    for index, task_id in enumerate(task_ids):
        outcomes = [report.tasks[index] for report in reports]
        run_rewards = [outcome.selection_reward for outcome in outcomes]
        # Errored trials count as 0, as selection counts them (P8).
        trial_rewards = {trial.reward if trial.status == "scored" else 0.0
                         for outcome in outcomes for trial in outcome.trials}  # fmt: skip
        tasks.append({
            "task_id": task_id,
            "run_rewards": run_rewards,
            "min": min(run_rewards),
            "max": max(run_rewards),
            "spread": max(run_rewards) - min(run_rewards),
            "flips": len(trial_rewards) > 1,
        })  # fmt: skip
    flipping = sum(1 for task in tasks if task["flips"])
    return {
        "suite": first.suite,
        "split": first.split,
        "candidate_id": first.candidate_id,
        "trials_per_task": first.trials_per_task,
        "runs": len(reports),
        "run_scores": scores,
        "mean": statistics.fmean(scores),
        "sd": sd,
        "sd_relative_error": sd_relative_error(len(reports)),
        "z": Z_TWO_SIDED_95,
        "mde": mde,
        "mde_method": MDE_METHOD,
        "score_step": step,
        "suggested_margin": suggested_margin(mde=mde, step=step),
        "margin_rule": MARGIN_RULE,
        "n_tasks": len(tasks),
        "n_flipping_tasks": flipping,
        "flip_rate": flipping / len(tasks) if tasks else 0.0,
        "n_trials": sum(report.n_trials for report in reports),
        "n_errored": sum(report.n_errored for report in reports),
        "cost_usd": sum(report.cost_usd for report in reports),
        "tasks": tasks,
    }


def noise_record(reports: Sequence[EvalReport], *, config: ExperimentConfig, seed_id: str,
                 execution: Mapping[str, Any], report_paths: Sequence[str], measured_at: str,
                 runs_requested: int, stopped_reason: str) -> dict[str, Any]:  # fmt: skip
    """The whole noise.json: what was measured, under which settings, and the statistics.

    `runs_requested` is what --runs asked for; `stopped_reason` says whether all of them ran
    or the dollar cap stopped the measurement early (the loop's STOPPED_* values).
    """
    stats = summarize(reports)
    if stats["split"] != NOISE_SPLIT:
        raise NoiseError(f"the noise floor is measured on the {NOISE_SPLIT} split, not {stats['split']}")
    if runs_requested < len(reports):
        raise NoiseError(f"{len(reports)} runs finished but only {runs_requested} were requested")
    if stopped_reason not in STOP_REASONS:
        raise NoiseError(f"stopped_reason {stopped_reason!r} is not one of {list(STOP_REASONS)}")
    return {
        "schema_version": RECORD_SCHEMA_VERSION,
        "experiment": config.name,
        # [experiment] arm, so a reader pairs each noise record with its §7 arm without parsing names.
        "arm": config.arm,
        "config_path": str(config.config_path),
        "seed_id": seed_id,
        "model": _model_key(config),
        "score_settings": score_settings(config),
        "measured_at": measured_at,
        "execution": dict(execution),
        "runs_requested": runs_requested,
        "stopped_reason": stopped_reason,
        "reports": list(report_paths),
        **stats,
    }


def score_settings(config: ExperimentConfig) -> dict[str, Any]:
    """The resolved settings that change what a trial scores, JSON-safe as run_meta.json holds them.

    Round-tripped through JSON so a fresh value compares equal to one read back from a record.
    """
    resolved = snapshot(config)
    return json.loads(json.dumps({name: resolved[name] for name in SCORE_SETTINGS}))


def experiment_dir(config: ExperimentConfig) -> Path:
    """Where an experiment's noise records live: written there by `hive noise`, read by `hive run`."""
    return Path(config.output_dir) / config.name


def new_noise_dir(config: ExperimentConfig, timestamp: str) -> Path:
    return experiment_dir(config) / f"{NOISE_DIR_PREFIX}{timestamp}"


def run_dirname(index: int) -> str:
    return f"run-{index:02d}"


def write_noise_record(out_dir: Path, record: Mapping[str, Any]) -> Path:
    path = out_dir / NOISE_FILE
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def find_noise_record(config: ExperimentConfig) -> tuple[Path, dict[str, Any]] | None:
    """The newest readable record that matches the experiment's settings; None when none does.

    A match is the same suite, search split, model (provider, id and thinking level) and trials
    per task: the settings that change how noisy one evaluation is. Directory names carry a UTC
    timestamp, so the last in name order is the newest.
    """
    return find_noise_record_in(experiment_dir(config), suite=config.suite_name, model=_model_key(config),
                                trials_per_task=config.trials_per_task)  # fmt: skip


def find_noise_record_in(root: Path, *, suite: str, model: Mapping[str, Any],
                         trials_per_task: int) -> tuple[Path, dict[str, Any]] | None:  # fmt: skip
    """find_noise_record on plain settings, for readers that hold a run's recorded config, not a live one.

    `model` is {"provider", "id", "thinking"}, as run_meta.json's config snapshot records it.
    """
    if not root.is_dir():
        return None
    for directory in sorted(root.glob(f"{NOISE_DIR_PREFIX}*"), reverse=True):
        path = directory / NOISE_FILE
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            continue  # a half-written or hand-damaged record is no evidence; an older one may be
        if isinstance(record, dict) and _matches(record, suite=suite, model=model, trials_per_task=trials_per_task):
            return path, record
    return None


def noise_warnings(config: ExperimentConfig) -> list[str]:
    """What `hive run` should warn about before searching; empty when the margin is backed by a record."""
    found = find_noise_record(config)
    settings = (f"suite {config.suite_name}, model {model_label(_model_key(config))}, "
                f"{config.trials_per_task} trial(s) per task")  # fmt: skip
    if found is None:
        return [
            f"no noise record for {settings} under {experiment_dir(config)}: promotion_margin "
            f"{config.promotion_margin:g} is unmeasured (P1). Measure it with: "
            f"hive noise {config.config_path} --runs {SUGGESTED_RUNS}"
        ]
    path, record = found
    warnings = []
    # A matching record always has a usable MDE and suggested margin (_matches).
    suggested, mde = record["suggested_margin"], record["mde"]
    if config.promotion_margin < suggested:
        floor = record.get("score_step")
        basis = (f"the measured MDE {mde:.4f}, floored at one score step {floor:.4f}"
                 if _usable_margin(floor) else f"from the measured MDE {mde:.4f}")  # fmt: skip
        warnings.append(
            f"promotion_margin {config.promotion_margin:g} is below the suggested margin {suggested:.4f} "
            f"({basis}; {path}): a promotion by less than that can't be told from noise (P1); "
            f"consider promotion_margin = {suggested:.4f}"
        )
    seed_id = _seed_id(config)
    if seed_id is not None and record.get("seed_id") != seed_id:
        warnings.append(
            f"the noise record {path} measured seed {record.get('seed_id')}, but the seed is now {seed_id}; "
            "re-measure it with hive noise"
        )
    # Warned, not matched, like the seed: a container adds start-up time and timeouts, and an
    # unisolated agent can reach grading material (P7), so a host floor may not be a docker one.
    execution = record.get("execution")
    measured_on = execution.get("backend") if isinstance(execution, dict) else None
    if measured_on != config.execution_backend:
        warnings.append(
            f"the noise record {path} was measured on backend {measured_on or 'unrecorded'}, but this run uses "
            f"{config.execution_backend}; re-measure it with hive noise"
        )
    # Warned, not matched, like the backend: a shorter timeout or a lower call limit turns passes
    # into errors, so a floor measured under other settings may not be this run's.
    recorded = record.get("score_settings")
    current = score_settings(config)
    if not isinstance(recorded, dict):
        warnings.append(
            f"the noise record {path} does not say which agent and suite settings it was measured under; "
            "re-measure it with hive noise"
        )
    elif recorded != current:
        changed = [name for name in SCORE_SETTINGS if recorded.get(name) != current[name]]
        warnings.append(
            f"the noise record {path} was measured under other {', '.join(changed)} than this run uses; "
            "re-measure it with hive noise"
        )
    return warnings


def model_label(model: Mapping[str, Any]) -> str:
    """provider/id, plus the thinking level when one is set: how the summary and warnings name a model."""
    label = f"{model['provider']}/{model['id']}"
    return label if model.get("thinking") is None else f"{label} (thinking {model['thinking']})"


def _model_key(config: ExperimentConfig) -> dict[str, Any]:
    return {"provider": config.model.provider, "id": config.model.id, "thinking": config.model.thinking}


def _matches(record: Mapping[str, Any], *, suite: str, model: Mapping[str, Any], trials_per_task: int) -> bool:
    return (
        record.get("schema_version") == RECORD_SCHEMA_VERSION
        and _usable_margin(record.get("mde"))
        and _usable_margin(record.get("suggested_margin"))
        and record.get("suite") == suite
        and record.get("split") == NOISE_SPLIT
        and record.get("model") == dict(model)
        and record.get("trials_per_task") == trials_per_task
    )


def _usable_margin(value: object) -> bool:
    # A record whose MDE or suggested margin is missing, not a number or NaN can't back a margin;
    # treating it as a match would silence the warning it exists to give. bool is an int
    # subclass, so name it.
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _seed_id(config: ExperimentConfig) -> str | None:
    try:
        return Candidate.load(config.seed_candidate).id
    except CandidateError:
        return None  # the run itself reports a bad seed, with a better message than a warning could
