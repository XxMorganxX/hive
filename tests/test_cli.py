import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from hive.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]
DRYRUN_EXACT = REPO_ROOT / "experiments" / "dryrun-exact-answer.toml"
DRYRUN_PYTHON = REPO_ROOT / "experiments" / "dryrun-python-functions.toml"
EXACT_SEED = REPO_ROOT / "harnesses" / "scripted-exact-answer"


def one_error_line(stderr: str) -> str:
    lines = [line for line in stderr.splitlines() if line.strip() and line.startswith("hive: error")]
    assert len(lines) == 1, stderr
    assert "Traceback" not in stderr
    return lines[0]


# --- hive run --------------------------------------------------------------------------------


def test_run_dry_run_returns_0_and_prints_a_summary(tmp_path, capsys):
    code = main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"])
    out = capsys.readouterr().out
    assert code == 0
    run_dir = tmp_path / "dryrun-exact-answer" / "t"
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["stopped_reason"] == "completed"
    assert str(run_dir) in out
    assert "seed" in out and "final" in out
    assert f"{summary['seed_search_score']:.4f}" in out
    assert "held-out" in out
    assert "promotions: 0 of 2" in out
    assert "$0.00" in out


def test_run_summary_counts_generations_not_proposals_with_scopes(tmp_path, capsys):
    config = tmp_path / "scoped.toml"
    text = DRYRUN_EXACT.read_text().replace('kind = "null"', 'kind = "null"\nscopes = ["topology", "single_agent"]')
    config.write_text(text.replace('"../harnesses/', f'"{REPO_ROOT}/harnesses/'))
    code = main(["run", str(config), "--output-dir", str(tmp_path / "out"), "--run-id", "t"])
    out = capsys.readouterr().out
    assert code == 0
    assert "promotions: 0 of 2 generations (4 proposals: evaluated 2, duplicate 2)" in out


def test_run_python_functions_dry_run(tmp_path, capsys):
    code = main(["run", str(DRYRUN_PYTHON), "--output-dir", str(tmp_path), "--run-id", "t"])
    assert code == 0
    summary = json.loads((tmp_path / "dryrun-python-functions" / "t" / "summary.json").read_text())
    assert 0.0 < summary["seed_search_score"] < 1.0
    assert [row["status"] for row in summary["generations"]] == ["evaluated", "evaluated"]


def test_run_logs_progress_to_stderr(tmp_path, capsys):
    main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"])
    err = capsys.readouterr().err
    assert "generation 1" in err
    assert "held-out" in err


def test_run_into_an_existing_run_dir_is_a_user_error(tmp_path, capsys):
    assert main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"]) == 0
    capsys.readouterr()
    assert main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"]) == 2
    assert "already exists" in one_error_line(capsys.readouterr().err)


# --- hive eval -------------------------------------------------------------------------------


def test_eval_scores_the_seed_and_prints_a_per_task_table(tmp_path, capsys):
    code = main(["eval", str(DRYRUN_EXACT), "--output-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    [eval_dir] = (tmp_path / "dryrun-exact-answer").glob("eval-*")
    report = json.loads((eval_dir / "report.json").read_text())
    assert report["split"] == "search"
    assert report["trials_per_task"] == 2  # from the config
    for task in report["tasks"]:
        assert task["task_id"] in out
    assert "selection_score" in out
    assert f"{report['selection_score']:.4f}" in out
    assert str(eval_dir / "report.json") in out


def test_eval_accepts_candidate_split_and_trials(tmp_path, capsys):
    candidate = tmp_path / "other"
    shutil.copytree(EXACT_SEED, candidate)
    code = main(
        ["eval", str(DRYRUN_EXACT), "--candidate", str(candidate), "--split", "heldout", "--trials", "1",
         "--output-dir", str(tmp_path / "out")]
    )  # fmt: skip
    assert code == 0
    [eval_dir] = (tmp_path / "out" / "dryrun-exact-answer").glob("eval-*")
    report = json.loads((eval_dir / "report.json").read_text())
    assert report["split"] == "heldout"
    assert report["trials_per_task"] == 1
    assert "fill-rate" in capsys.readouterr().out


def test_eval_of_an_invalid_candidate_is_a_user_error(tmp_path, capsys):
    candidate = tmp_path / "broken"
    shutil.copytree(EXACT_SEED, candidate)
    (candidate / "responses.toml").write_text("= nope\n")
    code = main(["eval", str(DRYRUN_EXACT), "--candidate", str(candidate), "--output-dir", str(tmp_path)])
    assert code == 2
    assert "responses.toml" in one_error_line(capsys.readouterr().err)


def test_eval_into_a_run_scores_the_candidate_on_another_suite_under_crosssuite(tmp_path, capsys):
    assert main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"]) == 0
    run_dir = tmp_path / "dryrun-exact-answer" / "t"
    final = run_dir / "candidates" / json.loads((run_dir / "summary.json").read_text())["final_id"]
    capsys.readouterr()
    code = main(["eval", str(DRYRUN_PYTHON), "--candidate", str(final), "--suite", "exact_answer", "--split", "heldout",
                 "--into", str(run_dir)])  # fmt: skip
    assert code == 0
    out_dir = run_dir / "crosssuite" / "exact_answer"
    report = json.loads((out_dir / "report.json").read_text())
    assert report["suite"] == "exact_answer"
    assert report["split"] == "heldout"
    assert report["candidate_id"] == final.name
    assert json.loads((out_dir / "execution.json").read_text())["backend"] == "host"
    assert (out_dir / "trials").is_dir()
    assert str(out_dir / "report.json") in capsys.readouterr().out
    assert not list((tmp_path / "dryrun-python-functions").glob("eval-*"))


def test_eval_into_needs_suite_and_a_run_directory(tmp_path, capsys):
    assert main(["eval", str(DRYRUN_EXACT), "--into", str(tmp_path)]) == 2
    assert "--suite" in one_error_line(capsys.readouterr().err)
    assert main(["eval", str(DRYRUN_EXACT), "--suite", "exact_answer", "--into", str(tmp_path / "nope")]) == 2
    assert "run_meta.json" in one_error_line(capsys.readouterr().err)


def test_eval_into_refuses_to_overwrite_an_earlier_crosssuite_report(tmp_path, capsys):
    run_dir = tmp_path / "run"
    (run_dir / "crosssuite" / "exact_answer").mkdir(parents=True)
    (run_dir / "run_meta.json").write_text("{}")
    assert main(["eval", str(DRYRUN_EXACT), "--suite", "exact_answer", "--into", str(run_dir)]) == 2
    assert "already exists" in one_error_line(capsys.readouterr().err)


# --- hive noise ------------------------------------------------------------------------------


def dryrun_copy(tmp_path: Path, margin: str = "0.05") -> Path:
    """The exact_answer dry run, copied so a test can check the toml is left alone."""
    config = tmp_path / "dryrun.toml"
    text = DRYRUN_EXACT.read_text().replace('"../harnesses/', f'"{REPO_ROOT}/harnesses/')
    config.write_text(text.replace("promotion_margin = 0.05", f"promotion_margin = {margin}"))
    return config


def test_noise_evaluates_the_seed_n_times_and_writes_noise_json(tmp_path, capsys):
    code = main(["noise", str(DRYRUN_EXACT), "--runs", "3", "--output-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    [noise_dir] = (tmp_path / "dryrun-exact-answer").glob("noise-*")
    record = json.loads((noise_dir / "noise.json").read_text())
    assert record["runs"] == 3 and len(record["run_scores"]) == 3
    assert record["split"] == "search" and record["trials_per_task"] == 2
    assert record["execution"] == {"backend": "host", "isolated": False}
    for run in ("run-01", "run-02", "run-03"):
        assert (noise_dir / "runs" / run / "report.json").is_file()
    assert str(noise_dir / "noise.json") in out
    assert out.strip().splitlines()[-1].startswith(f"suggested promotion_margin: {record['suggested_margin']:.4f}")


def test_noise_floors_a_zero_sd_at_one_score_step(tmp_path, capsys):
    # The scripted seed replays fixed answers, so every run scores the same: sd 0, MDE 0.
    assert main(["noise", str(DRYRUN_EXACT), "--runs", "3", "--output-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    [path] = tmp_path.rglob("noise.json")
    record = json.loads(path.read_text())
    assert record["sd"] == 0.0 and record["mde"] == 0.0
    step = 1 / (record["n_tasks"] * record["trials_per_task"])
    assert record["score_step"] == step and record["suggested_margin"] == step
    assert f"suggested promotion_margin: {step:.4f}" in out and "score step" in out


def test_noise_names_a_model_without_a_thinking_level_as_the_rest_of_the_cli_does(tmp_path, capsys):
    assert main(["noise", str(DRYRUN_EXACT), "--runs", "3", "--output-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "thinking" not in out
    assert "model scripted/none," in out


def test_noise_honours_trials_and_never_writes_the_margin_into_the_config(tmp_path, capsys):
    config = dryrun_copy(tmp_path)
    before = config.read_text()
    assert main(["noise", str(config), "--runs", "3", "--trials", "1", "--output-dir", str(tmp_path / "out")]) == 0
    [path] = (tmp_path / "out").rglob("noise.json")
    assert json.loads(path.read_text())["trials_per_task"] == 1
    assert config.read_text() == before


def test_noise_with_fewer_than_three_runs_is_a_user_error_that_says_why(tmp_path, capsys):
    assert main(["noise", str(DRYRUN_EXACT), "--runs", "2", "--output-dir", str(tmp_path)]) == 2
    line = one_error_line(capsys.readouterr().err)
    assert "at least 3" in line and "sd" in line
    assert not (tmp_path / "dryrun-exact-answer").exists()


def test_noise_requires_runs(capsys):
    assert main(["noise", str(DRYRUN_EXACT)]) == 2


def test_noise_scores_only_the_search_split(tmp_path, capsys):
    from hive.registry import make_suite

    assert main(["noise", str(DRYRUN_EXACT), "--runs", "3", "--output-dir", str(tmp_path)]) == 0
    [path] = tmp_path.rglob("noise.json")
    scored = {task["task_id"] for task in json.loads(path.read_text())["tasks"]}
    suite = make_suite("exact_answer", {})
    assert scored == {task.id for task in suite.tasks("search")}
    walled = {task.id for split in ("validation", "heldout") for task in suite.tasks(split)}
    assert not scored & walled  # P7: the walled splits are never run


def price_every_trial(monkeypatch, cost_usd: float) -> None:
    """The scripted agent is free; give each of its trials a price so the dollar cap bites."""
    import dataclasses

    import hive.cli
    from hive.contracts import Usage

    real_evaluate = hive.cli.evaluate

    def priced_evaluate(*args, **kwargs):
        report = real_evaluate(*args, **kwargs)
        tasks = tuple(dataclasses.replace(task, trials=tuple(dataclasses.replace(trial, usage=Usage(cost_usd=cost_usd))
                                                             for trial in task.trials)) for task in report.tasks)  # fmt: skip
        return dataclasses.replace(report, tasks=tasks)

    monkeypatch.setattr(hive.cli, "evaluate", priced_evaluate)


def test_noise_refuses_a_record_when_the_cap_stops_it_below_the_minimum_runs(tmp_path, capsys, monkeypatch):
    # 6 tasks x 2 trials x $0.05 = $0.60 a run; the dry run's cap is $1.00, so a second run won't fit.
    price_every_trial(monkeypatch, 0.05)
    assert main(["noise", str(DRYRUN_EXACT), "--runs", "3", "--output-dir", str(tmp_path)]) == 2
    line = one_error_line(capsys.readouterr().err)
    assert "max_usd" in line and "1 of 3 runs" in line and "at least 3" in line
    assert not list(tmp_path.rglob("noise.json"))
    assert len(list(tmp_path.rglob("report.json"))) == 1


def test_noise_stops_cleanly_at_the_cap_and_records_the_runs_that_fit(tmp_path, capsys, monkeypatch):
    # $0.025 a trial is $0.30 a run: three runs spend $0.90, and a fourth would pass the $1.00 cap.
    price_every_trial(monkeypatch, 0.025)
    assert main(["noise", str(DRYRUN_EXACT), "--runs", "5", "--output-dir", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    [path] = tmp_path.rglob("noise.json")
    record = json.loads(path.read_text())
    assert (record["runs"], record["runs_requested"], record["stopped_reason"]) == (3, 5, "budget")
    assert len(record["run_scores"]) == 3 and len(record["reports"]) == 3
    assert record["cost_usd"] == pytest.approx(0.90)
    assert len(list(tmp_path.rglob("report.json"))) == 3
    assert "3 of 5 runs" in captured.out and "max_usd" in captured.out
    assert "noise run 4 of 5: " not in captured.err  # never started
    assert "would not fit under max_usd" in captured.err


def test_run_warns_without_a_noise_record_and_still_runs(tmp_path, capsys):
    code = main(["run", str(dryrun_copy(tmp_path)), "--output-dir", str(tmp_path / "out"), "--run-id", "t"])
    captured = capsys.readouterr()
    assert code == 0
    assert "no noise record" in captured.err and "hive noise" in captured.err


def test_run_is_quiet_once_a_matching_noise_record_backs_the_margin(tmp_path, capsys):
    # The dry run's sd is 0, so the floor sets the bar: one score step, 1 / (6 tasks x 2 trials).
    config, out = dryrun_copy(tmp_path, margin="0.1"), tmp_path / "out"
    assert main(["noise", str(config), "--runs", "3", "--output-dir", str(out)]) == 0
    capsys.readouterr()
    assert main(["run", str(config), "--output-dir", str(out), "--run-id", "t"]) == 0
    err = capsys.readouterr().err
    assert "noise record" not in err and "MDE" not in err


def test_run_warns_when_the_margin_is_below_the_recorded_mde(tmp_path, capsys):
    config, out = dryrun_copy(tmp_path, margin="0.0"), tmp_path / "out"
    assert main(["noise", str(config), "--runs", "3", "--output-dir", str(out)]) == 0
    capsys.readouterr()
    [path] = out.rglob("noise.json")
    record = json.loads(path.read_text())
    path.write_text(json.dumps({**record, "mde": 0.2, "suggested_margin": 0.2}))  # as a noisy agent would measure
    assert main(["run", str(config), "--output-dir", str(out), "--run-id", "t"]) == 0
    assert "below the suggested margin 0.2000" in capsys.readouterr().err


def test_run_warns_when_the_margin_is_below_one_score_step_though_the_sd_was_zero(tmp_path, capsys):
    config, out = dryrun_copy(tmp_path, margin="0.05"), tmp_path / "out"  # below 1/12, the dry run's step
    assert main(["noise", str(config), "--runs", "3", "--output-dir", str(out)]) == 0
    capsys.readouterr()
    assert main(["run", str(config), "--output-dir", str(out), "--run-id", "t"]) == 0
    err = capsys.readouterr().err
    assert "below the suggested margin 0.0833" in err and "score step" in err


def test_run_warns_when_the_noise_record_used_other_trials_per_task(tmp_path, capsys):
    config, out = dryrun_copy(tmp_path), tmp_path / "out"
    assert main(["noise", str(config), "--runs", "3", "--trials", "1", "--output-dir", str(out)]) == 0
    capsys.readouterr()
    assert main(["run", str(config), "--output-dir", str(out), "--run-id", "t"]) == 0
    assert "no noise record" in capsys.readouterr().err


# --- hive validate ---------------------------------------------------------------------------


def test_validate_prints_ok_for_a_valid_candidate(capsys):
    assert main(["validate", str(EXACT_SEED)]) == 0
    assert capsys.readouterr().out.strip() == "OK"


def test_validate_lists_problems_and_returns_1(tmp_path, capsys):
    candidate = tmp_path / "broken"
    shutil.copytree(EXACT_SEED, candidate)
    (candidate / "candidate.toml").write_text('schema_version = 1\nagent = "scripted"\n[valves]\nx = 1\n')
    assert main(["validate", str(candidate)]) == 1
    out = capsys.readouterr().out
    assert "valves" in out
    assert "OK" not in out


def test_validate_of_a_directory_without_a_manifest_is_a_user_error(tmp_path, capsys):
    assert main(["validate", str(tmp_path)]) == 2
    assert "candidate.toml" in one_error_line(capsys.readouterr().err)


def test_validate_of_an_unknown_agent_is_a_user_error(tmp_path, capsys):
    (tmp_path / "candidate.toml").write_text('schema_version = 1\nagent = "nonexistent"\n')
    assert main(["validate", str(tmp_path)]) == 2
    assert "nonexistent" in one_error_line(capsys.readouterr().err)


# --- user errors -----------------------------------------------------------------------------


def test_missing_config_is_a_one_line_user_error(tmp_path, capsys):
    assert main(["run", str(tmp_path / "nope.toml")]) == 2
    assert "not found" in one_error_line(capsys.readouterr().err)


def test_config_with_several_problems_is_still_one_line(tmp_path, capsys):
    config = tmp_path / "bad.toml"
    config.write_text('[experiment]\nname = "x"\n[loop]\ntrial = 1\n')
    assert main(["run", str(config)]) == 2
    line = one_error_line(capsys.readouterr().err)
    assert "seed_candidate" in line and "max_usd" in line


def test_bad_arguments_return_2(capsys):
    assert main(["eval"]) == 2
    assert main(["nonsense"]) == 2


def test_no_subcommand_returns_2(capsys):
    assert main([]) == 2


def test_python_dash_m_hive_runs_the_cli(tmp_path):
    completed = subprocess.run(
        [sys.executable, "-m", "hive", "validate", str(EXACT_SEED)], capture_output=True, text=True, cwd=REPO_ROOT
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "OK"


# --- the model gateway -----------------------------------------------------------------------

# A made-up stand-in for the provider key. Never a real key.
PLACEHOLDER_KEY = "sk-placeholder-provider-key-for-cli-tests"


@pytest.fixture
def upstream():
    from fakes.fake_openai_upstream import FakeOpenAIUpstream

    with FakeOpenAIUpstream() as fake:
        yield fake


def openai_config(tmp_path: Path, upstream_url: str) -> Path:
    seed = tmp_path / "seed"
    shutil.copytree(EXACT_SEED, seed)
    manifest = seed / "candidate.toml"
    manifest.write_text(manifest.read_text().replace('agent = "scripted"', 'agent = "loop_fixtures:GatewayScriptedAdapter"'))
    path = tmp_path / "openai.toml"
    path.write_text(f"""
[experiment]
name = "openai-test"
seed_candidate = "seed"
output_dir = "out"

[model]
provider = "openai"
id = "gpt-5-nano"
thinking = "low"
prices = {{ input = 0.05, output = 0.40, cache_read = 0.005 }}
upstream_url = "{upstream_url}"

[suite]
name = "exact_answer"

[evaluation]
trials_per_task = 1

[loop]
generations = 0
max_usd = 1.0

[overseer]
kind = "null"
""")
    return path


@pytest.mark.parametrize("command", ["run", "eval"])
def test_a_missing_provider_key_is_a_user_error_and_creates_nothing(tmp_path, capsys, monkeypatch, upstream, command):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    config = openai_config(tmp_path, upstream.url)
    assert main([command, str(config)]) == 2
    assert "OPENAI_API_KEY" in one_error_line(capsys.readouterr().err)
    assert not (tmp_path / "out").exists()
    assert upstream.requests == []


def test_eval_sends_every_trial_through_the_gateway_and_writes_no_key(tmp_path, capsys, monkeypatch, upstream):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    assert main(["eval", str(openai_config(tmp_path, upstream.url))]) == 0
    capsys.readouterr()
    [eval_dir] = (tmp_path / "out" / "openai-test").iterdir()
    ledgers = list(eval_dir.rglob("gateway.json"))
    assert ledgers and len(ledgers) == len(upstream.requests)
    report = json.loads((eval_dir / "report.json").read_text())
    assert report["cost_usd"] > 0
    for path in eval_dir.rglob("*"):
        if path.is_file():
            assert PLACEHOLDER_KEY.encode() not in path.read_bytes(), path


def test_run_with_a_real_provider_records_the_gateway_but_not_the_key(tmp_path, capsys, monkeypatch, upstream):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    assert main(["run", str(openai_config(tmp_path, upstream.url)), "--run-id", "t"]) == 0
    capsys.readouterr()
    run_dir = tmp_path / "out" / "openai-test" / "t"
    meta = json.loads((run_dir / "run_meta.json").read_text())
    assert meta["model_gateway"]["key_env"] == "OPENAI_API_KEY"
    assert meta["spent_usd"] > 0
    for path in run_dir.rglob("*"):
        if path.is_file():
            assert PLACEHOLDER_KEY.encode() not in path.read_bytes(), path
