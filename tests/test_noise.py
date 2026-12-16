"""The noise floor (P1): its statistics, its record, and the lookup `hive run` warns from."""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import pytest

from hive.candidate import Candidate
from hive.config import load_experiment
from hive.contracts import ModelSpec, Usage
from hive.evaluate import EvalReport, TaskOutcome, TrialOutcome
from hive.noise import (
    MIN_RUNS,
    NOISE_FILE,
    Z_TWO_SIDED_95,
    NoiseError,
    check_noise_arguments,
    find_noise_record,
    minimum_detectable_effect,
    new_noise_dir,
    next_run_fits,
    noise_record,
    noise_warnings,
    score_step,
    suggested_margin,
    summarize,
    write_noise_record,
)
from hive.loop import STOPPED_BUDGET, STOPPED_COMPLETED

REPO_ROOT = Path(__file__).resolve().parents[1]
DRYRUN_EXACT = REPO_ROOT / "experiments" / "dryrun-exact-answer.toml"
MODEL = ModelSpec(provider="scripted", id="none")


def trial(task_id: str, number: int, reward: float | None, cost: float = 0.0) -> TrialOutcome:
    scored = reward is not None
    return TrialOutcome(
        task_id=task_id, trial=number, status="scored" if scored else "errored", reward=reward,
        error_class=None if scored else "timeout", detail="", usage=Usage(cost_usd=cost), wall_clock_s=0.1,
        trial_dir=f"trials/{task_id}/{number}",
    )  # fmt: skip


def report(rewards: dict[str, list[float | None]], cost_per_trial: float = 0.0, **overrides) -> EvalReport:
    """One evaluation: task id -> the reward of each trial (None for an errored trial)."""
    tasks = tuple(
        TaskOutcome(task_id=task_id, trials=tuple(trial(task_id, n, r, cost_per_trial) for n, r in enumerate(values, 1)))
        for task_id, values in rewards.items()
    )
    fields = {"candidate_id": "seed-1", "suite": "exact_answer", "split": "search", "model": MODEL.qualified,
              "trials_per_task": len(next(iter(rewards.values()), [])), "tasks": tasks}  # fmt: skip
    return EvalReport(**{**fields, **overrides})


# --- the statistics --------------------------------------------------------------------------


def test_mde_is_z_times_root_two_times_the_sd():
    assert minimum_detectable_effect(0.1) == pytest.approx(Z_TWO_SIDED_95 * math.sqrt(2) * 0.1)
    assert minimum_detectable_effect(0.0) == 0.0
    assert Z_TWO_SIDED_95 == pytest.approx(1.96, abs=1e-3)


def test_summarize_records_every_run_score_their_mean_and_sample_sd():
    reports = [report({"a": [1.0], "b": [0.0]}), report({"a": [1.0], "b": [1.0]}), report({"a": [0.0], "b": [0.0]})]
    stats = summarize(reports)
    assert stats["run_scores"] == [0.5, 1.0, 0.0]
    assert stats["mean"] == pytest.approx(0.5)
    assert stats["sd"] == pytest.approx(0.5)  # sample sd (n - 1), not population
    assert stats["mde"] == pytest.approx(minimum_detectable_effect(0.5))


def test_a_task_flips_when_any_trial_in_any_run_differs():
    reports = [
        report({"steady": [1.0, 1.0], "within-run": [1.0, 0.0], "across-runs": [0.0, 0.0]}),
        report({"steady": [1.0, 1.0], "within-run": [1.0, 0.0], "across-runs": [0.0, 0.0]}),
        report({"steady": [1.0, 1.0], "within-run": [1.0, 0.0], "across-runs": [1.0, 1.0]}),
    ]
    stats = summarize(reports)
    flips = {task["task_id"]: task["flips"] for task in stats["tasks"]}
    assert flips == {"steady": False, "within-run": True, "across-runs": True}
    assert stats["n_flipping_tasks"] == 2
    assert stats["flip_rate"] == pytest.approx(2 / 3)


def test_an_errored_trial_counts_as_zero_as_selection_counts_it():
    reports = [report({"a": [0.0]}), report({"a": [None]}), report({"a": [0.0]})]
    stats = summarize(reports)
    assert stats["flip_rate"] == 0.0
    assert stats["n_errored"] == 1


def test_an_errored_trial_lowers_the_run_score_as_selection_does():
    reports = [report({"a": [1.0, 1.0]}), report({"a": [1.0, None]}), report({"a": [1.0, 1.0]})]
    assert summarize(reports)["run_scores"] == [1.0, 0.5, 1.0]


def test_per_task_spread_is_over_the_runs_task_rewards():
    reports = [report({"a": [1.0, 0.0]}), report({"a": [1.0, 1.0]}), report({"a": [0.0, 0.0]})]
    [task] = summarize(reports)["tasks"]
    assert task["run_rewards"] == [0.5, 1.0, 0.0]
    assert (task["min"], task["max"], task["spread"]) == (0.0, 1.0, 1.0)


def test_summarize_adds_up_the_cost_of_every_run():
    reports = [report({"a": [1.0, 1.0]}, cost_per_trial=0.01) for _ in range(3)]
    assert summarize(reports)["cost_usd"] == pytest.approx(0.06)


def test_summarize_refuses_fewer_than_the_minimum_runs():
    with pytest.raises(NoiseError, match=str(MIN_RUNS)):
        summarize([report({"a": [1.0]})] * (MIN_RUNS - 1))


def test_summarize_refuses_runs_that_scored_different_things():
    with pytest.raises(NoiseError, match="trials_per_task"):
        summarize([report({"a": [1.0]}), report({"a": [1.0]}), report({"a": [1.0, 1.0]})])
    with pytest.raises(NoiseError, match="tasks"):
        summarize([report({"a": [1.0]}), report({"a": [1.0]}), report({"b": [1.0]})])


def test_summarize_refuses_runs_that_scored_no_tasks():
    with pytest.raises(NoiseError, match="no tasks"):
        summarize([report({}, trials_per_task=1)] * MIN_RUNS)


# --- the margin floor ------------------------------------------------------------------------


def test_one_score_step_is_one_trial_of_one_task():
    assert score_step(n_tasks=6, trials_per_task=2) == pytest.approx(1 / 12)
    assert score_step(n_tasks=30, trials_per_task=1) == pytest.approx(1 / 30)


def test_the_suggested_margin_is_the_mde_floored_at_one_step():
    assert suggested_margin(mde=0.0, step=0.25) == 0.25
    assert suggested_margin(mde=0.3, step=0.25) == 0.3


def test_a_zero_sd_suggests_one_score_step_not_a_zero_margin():
    reports = [report({"a": [1.0, 0.0], "b": [1.0, 1.0]})] * MIN_RUNS  # identical runs: sd 0 by chance
    stats = summarize(reports)
    assert stats["sd"] == 0.0 and stats["mde"] == 0.0  # the raw measurement is kept as measured
    assert stats["score_step"] == pytest.approx(1 / 4)
    assert stats["suggested_margin"] == pytest.approx(1 / 4)
    assert "1 / (search tasks x trials per task)" in stats["margin_rule"]


def test_the_floor_never_lowers_an_mde_above_one_step():
    reports = [report({"a": [1.0], "b": [1.0]}), report({"a": [0.0], "b": [0.0]}), report({"a": [1.0], "b": [0.0]})]
    stats = summarize(reports)
    assert stats["mde"] > stats["score_step"]
    assert stats["suggested_margin"] == stats["mde"]


def test_fractional_rewards_keep_the_floor_at_one_whole_trial():
    # A partial-credit suite can move the score by less than a step; the floor stays a whole step.
    reports = [report({"a": [0.25, 0.25], "b": [0.5, 0.5]})] * MIN_RUNS
    stats = summarize(reports)
    assert stats["score_step"] == pytest.approx(1 / 4)
    assert stats["suggested_margin"] == pytest.approx(1 / 4)
    assert "fractional" in stats["margin_rule"]


def test_too_few_runs_is_refused_with_the_reason():
    with pytest.raises(NoiseError) as refused:
        check_noise_arguments(runs=2, trials_per_task=1)
    assert "at least 3" in str(refused.value) and "sd" in str(refused.value)


def test_fewer_than_one_trial_per_task_is_refused():
    with pytest.raises(NoiseError, match="trials"):
        check_noise_arguments(runs=3, trials_per_task=0)


def test_the_minimum_runs_and_one_trial_are_accepted():
    check_noise_arguments(runs=MIN_RUNS, trials_per_task=1)


# --- the dollar cap (P12) --------------------------------------------------------------------


def test_the_first_run_always_starts_because_nothing_prices_it_yet():
    assert next_run_fits([], max_usd=0.01)


def test_a_run_is_not_started_when_the_dearest_run_so_far_would_overshoot_the_cap():
    assert next_run_fits([0.30, 0.40], max_usd=1.10)
    assert not next_run_fits([0.30, 0.40], max_usd=1.09)


def test_a_run_is_not_started_once_the_cap_is_spent():
    assert not next_run_fits([1.0], max_usd=1.0)


def test_free_runs_always_fit():
    assert next_run_fits([0.0] * 10, max_usd=0.01)


# --- the record and its lookup ---------------------------------------------------------------


def dryrun_config(tmp_path: Path, **overrides):
    config = dataclasses.replace(load_experiment(DRYRUN_EXACT), output_dir=tmp_path)
    return dataclasses.replace(config, **overrides)


def write_record(config, timestamp: str, sd: float = 0.0, seed_id: str | None = None,
                 backend: str = "host", **fields) -> Path:  # fmt: skip
    # 20 tasks x 2 trials: one score step is 0.025, below the 0.05 margin the dry runs use.
    stats_reports = [report({f"t{n}": [1.0, 1.0] for n in range(20)})] * MIN_RUNS
    seed_id = seed_id if seed_id is not None else Candidate.load(config.seed_candidate).id
    record = noise_record(stats_reports, config=config, seed_id=seed_id,
                          execution={"backend": backend, "isolated": backend != "host"}, report_paths=[],
                          measured_at="2026-11-29T00:00:00+00:00", runs_requested=MIN_RUNS,
                          stopped_reason=STOPPED_COMPLETED)  # fmt: skip
    mde = minimum_detectable_effect(sd)
    record.update(sd=sd, mde=mde, suggested_margin=suggested_margin(mde=mde, step=record["score_step"]))
    record.update(fields)
    out_dir = new_noise_dir(config, timestamp)
    out_dir.mkdir(parents=True)
    return write_noise_record(out_dir, record)


def test_the_record_names_what_it_measured(tmp_path):
    config = dryrun_config(tmp_path)
    path = write_record(config, "20261129-000000")
    record = json.loads(path.read_text())
    assert path.name == NOISE_FILE
    assert record["suite"] == "exact_answer" and record["split"] == "search"
    assert record["model"] == {"provider": "scripted", "id": "none", "thinking": None}
    assert record["trials_per_task"] == 2
    assert record["execution"] == {"backend": "host", "isolated": False}
    assert "sqrt(2)" in record["mde_method"]
    assert record["runs_requested"] == MIN_RUNS and record["stopped_reason"] == STOPPED_COMPLETED


def test_the_record_holds_the_settings_that_change_scores(tmp_path):
    config = dryrun_config(tmp_path, agent_settings={"timeout_s": 300}, suite_settings={"tasks": "all"})
    record = json.loads(write_record(config, "20261129-000000").read_text())
    assert record["score_settings"] == {
        "agent_settings": {"timeout_s": 300},
        "suite_settings": {"tasks": "all"},
        "max_model_calls_per_trial": config.max_model_calls_per_trial,
    }


def test_the_record_names_the_experiment_arm(tmp_path):
    record = json.loads(write_record(dryrun_config(tmp_path, arm="fixed:peer"), "20261129-000000").read_text())
    assert record["arm"] == "fixed:peer"


def test_the_record_of_a_config_without_an_arm_says_none(tmp_path):
    record = json.loads(write_record(dryrun_config(tmp_path, arm=None), "20261129-000000").read_text())
    assert "arm" in record and record["arm"] is None


def test_a_record_cut_short_by_the_budget_says_so(tmp_path):
    config = dryrun_config(tmp_path)
    record = json.loads(write_record(config, "20261129-000000", runs_requested=5, stopped_reason=STOPPED_BUDGET)
                        .read_text())  # fmt: skip
    assert (record["runs"], record["runs_requested"], record["stopped_reason"]) == (MIN_RUNS, 5, "budget")


def test_noise_record_refuses_more_runs_than_were_requested(tmp_path):
    with pytest.raises(NoiseError, match="requested"):
        noise_record([report({"a": [1.0]})] * MIN_RUNS, config=dryrun_config(tmp_path), seed_id="s", execution={},
                     report_paths=[], measured_at="", runs_requested=MIN_RUNS - 1,
                     stopped_reason=STOPPED_COMPLETED)  # fmt: skip


def test_a_record_is_found_from_the_experiments_output_dir(tmp_path):
    config = dryrun_config(tmp_path)
    path = write_record(config, "20261129-000000")
    found = find_noise_record(config)
    assert found is not None and found[0] == path


def test_the_newest_matching_record_wins(tmp_path):
    config = dryrun_config(tmp_path)
    write_record(config, "20261129-000000")
    newer = write_record(config, "20261129-120000")
    assert find_noise_record(config)[0] == newer


@pytest.mark.parametrize(
    "change",
    [
        {"trials_per_task": 3},
        {"suite_name": "python_functions"},
        {"model": ModelSpec(provider="scripted", id="other")},
        {"model": ModelSpec(provider="scripted", id="none", thinking="low")},
    ],
)
def test_a_record_for_other_settings_does_not_match(tmp_path, change):
    write_record(dryrun_config(tmp_path), "20261129-000000")
    assert find_noise_record(dryrun_config(tmp_path, **change)) is None


def test_an_unreadable_record_is_skipped(tmp_path):
    config = dryrun_config(tmp_path)
    broken = new_noise_dir(config, "20261129-120000")
    broken.mkdir(parents=True)
    (broken / NOISE_FILE).write_text("{ not json")
    good = write_record(config, "20261129-000000")
    assert find_noise_record(config)[0] == good


def test_a_record_that_is_not_a_json_object_is_skipped(tmp_path):
    config = dryrun_config(tmp_path)
    odd = new_noise_dir(config, "20261129-000000")
    odd.mkdir(parents=True)
    (odd / NOISE_FILE).write_text("[1, 2, 3]\n")
    assert find_noise_record(config) is None


@pytest.mark.parametrize("field", ["mde", "suggested_margin"])
@pytest.mark.parametrize("value", [None, "0.1", float("nan"), -0.1, True])
def test_a_record_without_a_usable_margin_does_not_back_the_margin(tmp_path, field, value):
    config = dryrun_config(tmp_path)
    write_record(config, "20261129-000000", **{field: value})
    assert find_noise_record(config) is None
    [warning] = noise_warnings(config)
    assert "no noise record" in warning


@pytest.mark.parametrize("version", [1, 99])
def test_a_record_of_another_schema_version_is_skipped(tmp_path, version):
    # Version 1 records carry no floored margin or score settings, so they can't back a margin.
    config = dryrun_config(tmp_path)
    write_record(config, "20261129-000000", schema_version=version)
    assert find_noise_record(config) is None


# --- the warnings `hive run` prints ----------------------------------------------------------


def test_no_record_is_a_warning_that_says_how_to_measure_it(tmp_path):
    [warning] = noise_warnings(dryrun_config(tmp_path))
    assert "no noise record" in warning
    assert "hive noise" in warning and "exact_answer" in warning


def test_a_margin_at_or_above_the_mde_gives_no_warning(tmp_path):
    config = dryrun_config(tmp_path, promotion_margin=0.05)
    write_record(config, "20261129-000000", sd=0.01)  # MDE about 0.028
    assert noise_warnings(config) == []


def test_a_margin_below_the_mde_is_a_warning(tmp_path):
    config = dryrun_config(tmp_path, promotion_margin=0.05)
    write_record(config, "20261129-000000", sd=0.1)  # MDE about 0.277
    [warning] = noise_warnings(config)
    assert "promotion_margin 0.05" in warning and "0.2772" in warning


def test_a_margin_of_zero_is_a_warning_even_when_the_measured_sd_was_zero(tmp_path):
    config = dryrun_config(tmp_path, promotion_margin=0.0)
    write_record(config, "20261129-000000", sd=0.0)  # MDE 0, floored at one step, 0.025
    [warning] = noise_warnings(config)
    assert "promotion_margin 0" in warning and "0.0250" in warning and "score step" in warning


def test_a_margin_at_the_floor_with_a_zero_sd_gives_no_warning(tmp_path):
    config = dryrun_config(tmp_path, promotion_margin=0.025)
    write_record(config, "20261129-000000", sd=0.0)
    assert noise_warnings(config) == []


@pytest.mark.parametrize(
    "change, named",
    [
        ({"agent_settings": {"timeout_s": 60}}, "agent_settings"),
        ({"suite_settings": {"tasks": "all"}}, "suite_settings"),
        ({"max_model_calls_per_trial": 7}, "max_model_calls_per_trial"),
    ],
)
def test_a_record_measured_under_other_score_settings_is_a_warning(tmp_path, change, named):
    write_record(dryrun_config(tmp_path), "20261129-000000")
    [warning] = noise_warnings(dryrun_config(tmp_path, **change))
    assert named in warning and "re-measure" in warning


def test_a_record_with_no_score_settings_is_a_warning(tmp_path):
    config = dryrun_config(tmp_path)
    write_record(config, "20261129-000000", score_settings=None)
    [warning] = noise_warnings(config)
    assert "settings" in warning and "re-measure" in warning


def test_a_record_of_another_seed_is_a_warning(tmp_path):
    config = dryrun_config(tmp_path)
    write_record(config, "20261129-000000", seed_id="an-older-seed")
    [warning] = noise_warnings(config)
    assert "an-older-seed" in warning


def test_a_record_measured_on_another_execution_backend_is_a_warning(tmp_path):
    config = dryrun_config(tmp_path)  # backend "host"
    write_record(config, "20261129-000000", backend="docker")
    [warning] = noise_warnings(config)
    assert "docker" in warning and "host" in warning


def test_the_warning_names_the_thinking_level_only_when_one_is_set(tmp_path):
    [plain] = noise_warnings(dryrun_config(tmp_path))
    assert "thinking" not in plain
    [effort] = noise_warnings(dryrun_config(tmp_path, model=ModelSpec(provider="scripted", id="none", thinking="low")))
    assert "thinking low" in effort
