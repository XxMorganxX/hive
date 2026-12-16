import json
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

import loop_fixtures
from fakes.fake_openai_upstream import CHAT_USAGE, FakeOpenAIUpstream
from hive.candidate import Candidate
from hive.config import ExperimentConfig
from hive.contracts import ModelSpec, Usage
from hive.extensions import render_extension_guide
from hive.loop import ExperimentSummary, LoopError, run_experiment
from hive.pricing import Prices

REPO_ROOT = Path(__file__).resolve().parents[1]
EXACT_SEED = REPO_ROOT / "harnesses" / "scripted-exact-answer"
EXACT_HELDOUT_IDS = ("fill-rate", "count-letter-a", "unit-price", "date-offset")
SEED_SCORE = 0.5  # the scripted exact_answer seed answers 3 of 6 search tasks correctly


@pytest.fixture(autouse=True)
def reset_fixture_state():
    loop_fixtures.RecordingOverseer.reset()
    loop_fixtures.CrashingOverseer.workspaces = []
    yield


def make_config(tmp_path: Path, **overrides: Any) -> ExperimentConfig:
    seed = tmp_path / "seed"
    if not seed.exists():
        shutil.copytree(EXACT_SEED, seed)
    values: dict[str, Any] = dict(
        name="loop-test",
        config_path=tmp_path / "experiment.toml",
        seed_candidate=seed,
        output_dir=tmp_path / "out",
        model=ModelSpec(provider="scripted", id="none"),
        agent_settings={},
        suite_name="exact_answer",
        suite_settings={},
        trials_per_task=1,
        concurrency=2,
        generations=1,
        promotion_margin=0.05,
        max_usd=1.0,
        overseer_kind="null",
        overseer_settings={},
        # The fixture overseers' rationales cite nothing; the citation tests turn the check on.
        require_citations=False,
    )
    values.update(overrides)
    return ExperimentConfig(**values)


def fixture(name: str) -> str:
    return f"loop_fixtures:{name}"


def rows(summary: ExperimentSummary) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (summary.run_dir / "generations.jsonl").read_text().splitlines()]


def run(tmp_path: Path, **overrides: Any) -> ExperimentSummary:
    return run_experiment(make_config(tmp_path, **overrides), run_id="r1")


# --- promotion -------------------------------------------------------------------------------


def test_child_that_beats_the_incumbent_by_more_than_the_margin_is_promoted(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), promotion_margin=0.05)
    [row] = summary.generations
    assert row["status"] == "evaluated"
    assert row["promoted"] is True
    assert row["child_selection_score"] == pytest.approx(4 / 6)
    assert row["incumbent_score_before"] == pytest.approx(SEED_SCORE)
    assert summary.final_id == row["child_id"] != summary.seed_id
    assert summary.final_search_score == pytest.approx(4 / 6)


def test_promoted_child_becomes_the_incumbent_for_the_next_generation(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), generations=2)
    first, second = summary.generations
    assert second["incumbent_before"] == first["child_id"]
    assert second["incumbent_score_before"] == pytest.approx(4 / 6)
    assert second["promoted"] is True
    assert summary.final_id == second["child_id"]
    assert summary.final_search_score == pytest.approx(5 / 6)


def test_child_within_the_margin_is_not_promoted(tmp_path):
    # One more correct task is +1/6 = 0.1667, which does not clear a 0.2 margin.
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), promotion_margin=0.2)
    [row] = summary.generations
    assert row["status"] == "evaluated"
    assert row["promoted"] is False
    assert "margin" in row["reason"]
    assert summary.final_id == summary.seed_id


def test_worse_child_is_rejected(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("WorseningOverseer"))
    [row] = summary.generations
    assert row["status"] == "evaluated"
    assert row["promoted"] is False
    assert row["child_selection_score"] == pytest.approx(2 / 6)
    assert summary.final_id == summary.seed_id


def test_decisions_compare_against_the_seed_report_not_the_incumbent(tmp_path):
    # The seed floor can't bind in this loop (an incumbent is never below the seed), so
    # check the wiring instead: after a promotion, the floor still quotes the seed's score.
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), generations=2)
    second = summary.generations[1]
    assert f"seed {SEED_SCORE:.4f}" in second["reason"]
    assert f"incumbent {4 / 6:.4f}" in second["reason"]


# --- proposal statuses -----------------------------------------------------------------------


def test_missing_proposal_is_recorded_without_any_evaluation(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("NoProposalOverseer"))
    [row] = summary.generations
    assert row["status"] == "no_proposal"
    assert row["promoted"] is False
    assert row["error"] == "could not think of anything"
    assert row["child_id"] is None
    assert row["overseer_cost_usd"] == pytest.approx(0.25)
    assert row["eval_cost_usd"] == 0.0
    assert not (summary.run_dir / "evals" / "gen-001").exists()


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("no_manifest", "candidate.toml"),
        ("other_agent", "agent"),
        ("bad_responses", "responses.toml"),
        ("outside_workspace", "outside the overseer workspace"),
        ("symlink", "symlink"),
    ],
)
def test_invalid_proposal_is_recorded_with_reasons_and_never_evaluated(tmp_path, mode, expected):
    summary = run(tmp_path, overseer_kind=fixture("InvalidOverseer"), overseer_settings={"mode": mode})
    [row] = summary.generations
    assert row["status"] == "invalid"
    assert row["promoted"] is False
    assert expected in row["reason"]
    assert not (summary.run_dir / "evals" / "gen-001").exists()
    assert summary.final_id == summary.seed_id


def test_unchanged_copy_from_an_overseer_that_claims_changes_is_not_evaluated(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("UnchangedClaimingOverseer"))
    [row] = summary.generations
    assert row["status"] == "unchanged"
    assert row["child_id"] == summary.seed_id
    assert not (summary.run_dir / "evals" / "gen-001").exists()


def test_repeat_of_an_already_evaluated_child_is_a_duplicate_with_the_earlier_score(tmp_path):
    # The worsening overseer is deterministic and the incumbent never changes, so
    # generation 2 proposes exactly the generation-1 child again.
    summary = run(tmp_path, overseer_kind=fixture("WorseningOverseer"), generations=2)
    first, second = summary.generations
    assert first["status"] == "evaluated"
    assert second["status"] == "duplicate"
    assert second["child_id"] == first["child_id"]
    assert second["child_selection_score"] == pytest.approx(first["child_selection_score"])
    assert second["promoted"] is False
    assert second["eval_cost_usd"] == 0.0
    assert not (summary.run_dir / "evals" / "gen-002").exists()


def test_null_overseer_re_evaluates_the_same_candidate_every_generation(tmp_path):
    summary = run(tmp_path, overseer_kind="null", generations=3)
    assert [row["status"] for row in summary.generations] == ["evaluated"] * 3
    assert {row["child_id"] for row in summary.generations} == {summary.seed_id}
    for generation in (1, 2, 3):
        report = json.loads((summary.run_dir / "evals" / f"gen-{generation:03d}" / "report.json").read_text())
        assert report["candidate_id"] == summary.seed_id
    # Identical scores never clear a positive margin.
    assert not any(row["promoted"] for row in summary.generations)


# --- budget ----------------------------------------------------------------------------------


def test_spend_at_or_above_the_cap_stops_the_loop(tmp_path):
    summary = run(
        tmp_path,
        overseer_kind=fixture("ExpensiveOverseer"),
        overseer_settings={"cost": 5.0},
        generations=3,
        max_usd=1.0,
    )
    assert summary.stopped_reason == "budget"
    assert len(summary.generations) == 1
    assert summary.total_cost_usd == pytest.approx(5.0)
    assert summary.generations[0]["spent_usd"] == pytest.approx(5.0)


def test_held_out_is_skipped_with_a_reason_when_the_budget_is_gone(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ExpensiveOverseer"), generations=1, max_usd=1.0)
    assert summary.heldout["seed"] is None
    assert summary.heldout["final"] is None
    assert "budget" in summary.heldout["skipped_reason"]
    assert not (summary.run_dir / "heldout").exists()


def test_completed_run_reports_completed(tmp_path):
    summary = run(tmp_path, generations=2)
    assert summary.stopped_reason == "completed"
    assert len(summary.generations) == 2


def test_zero_generations_evaluates_only_the_seed(tmp_path):
    summary = run(tmp_path, generations=0)
    assert summary.generations == ()
    assert summary.final_id == summary.seed_id
    assert summary.stopped_reason == "completed"


# --- held-out --------------------------------------------------------------------------------


def test_held_out_scores_seed_and_final_once_after_the_search(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    seed_report = json.loads((summary.run_dir / "heldout" / "seed" / "report.json").read_text())
    final_report = json.loads((summary.run_dir / "heldout" / "final" / "report.json").read_text())
    assert seed_report["split"] == final_report["split"] == "heldout"
    assert seed_report["candidate_id"] == summary.seed_id
    assert final_report["candidate_id"] == summary.final_id
    assert {task["task_id"] for task in seed_report["tasks"]} == set(EXACT_HELDOUT_IDS)
    assert summary.heldout["seed"]["selection_score"] == pytest.approx(0.0)
    assert summary.heldout["final"]["candidate_id"] == summary.final_id
    assert summary.heldout["skipped_reason"] is None


def test_held_out_is_evaluated_once_when_the_final_incumbent_is_the_seed(tmp_path):
    summary = run(tmp_path, overseer_kind="null")
    assert (summary.run_dir / "heldout" / "seed" / "report.json").is_file()
    assert not (summary.run_dir / "heldout" / "final").exists()
    assert summary.heldout["final"]["same_report_as_seed"] is True
    assert summary.heldout["final"]["report"] == summary.heldout["seed"]["report"]
    assert summary.heldout["final"]["selection_score"] == summary.heldout["seed"]["selection_score"]


def test_held_out_is_skipped_with_a_reason_when_the_suite_has_none(tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "candidate.toml").write_text('schema_version = 1\nagent = "scripted"\n')
    (seed / "responses.toml").write_text('default = "ok"\n')
    summary = run(tmp_path, suite_name=fixture("NoHeldoutSuite"))
    assert summary.heldout["seed"] is None
    assert "no held-out tasks" in summary.heldout["skipped_reason"]


def test_held_out_data_never_reaches_an_overseer(tmp_path):
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    summary = run(
        tmp_path, overseer_kind=fixture("RecordingOverseer"), overseer_settings={"run_dir": str(run_dir)}, generations=2
    )
    briefs = loop_fixtures.RecordingOverseer.briefs
    assert len(briefs) == 2
    assert loop_fixtures.RecordingOverseer.heldout_existed == [False, False]

    for brief in briefs:
        for path in (brief.incumbent_report, brief.evidence_dir, brief.incumbent.root):
            assert "heldout" not in Path(path).parts
        text = json.dumps(
            [brief.suite_description, brief.valves, brief.selection_rule, brief.metric.description, list(brief.history)]
        )
        for task_id in EXACT_HELDOUT_IDS:
            assert task_id not in text

    archived = sorted((summary.run_dir / "overseer").glob("gen-*/workspace"))
    assert len(archived) == 2
    for workspace in archived:
        assert (workspace / "context" / "report.json").is_file()  # the evidence really was copied
        for path in workspace.rglob("*"):
            assert "heldout" not in path.relative_to(workspace).parts
            if path.is_file():
                content = path.read_text(errors="replace")
                for task_id in EXACT_HELDOUT_IDS:
                    assert task_id not in content, f"{task_id} leaked into {path}"


def test_brief_carries_the_incumbent_snapshot_metric_rule_and_history(tmp_path):
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"), generations=2, promotion_margin=0.05)
    first, second = loop_fixtures.RecordingOverseer.briefs
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    assert first.generation == 1 and second.generation == 2
    # The brief holds copies of the incumbent's snapshot, report and evidence (see the integrity tests).
    assert first.incumbent.id == Candidate.load(run_dir / "candidates" / first.incumbent.id).id
    assert loop_fixtures.RecordingOverseer.reports[0] == json.loads((run_dir / "evals" / "gen-000" / "report.json").read_text())
    assert first.metric.name == "accuracy"
    assert "0.0500" in first.selection_rule
    assert "Scripted agent valves" in first.valves
    assert list(first.history) == []
    assert [row["generation"] for row in second.history] == [1]
    json.dumps(list(second.history))  # JSON-safe


# --- overseer workspace ----------------------------------------------------------------------


def test_overseer_workspace_is_a_temp_dir_outside_the_run_dir_and_the_repo(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [workspace] = loop_fixtures.RecordingOverseer.workspaces
    resolved = workspace.resolve()
    assert workspace.name.startswith("hive-overseer-")
    assert not resolved.is_relative_to(summary.run_dir.resolve())
    assert not resolved.is_relative_to(tmp_path.resolve())
    assert not resolved.is_relative_to(REPO_ROOT)
    assert not workspace.exists()  # removed once archived
    archived = summary.run_dir / "overseer" / "gen-001"
    assert (archived / "workspace" / "candidate" / "candidate.toml").is_file()
    proposal = json.loads((archived / "proposal.json").read_text())
    assert proposal["rationale"] == "recorded"
    assert proposal["error"] is None


def test_overseer_workspace_archive_preserves_symlinks(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("InvalidOverseer"), overseer_settings={"mode": "symlink"})
    link = summary.run_dir / "overseer" / "gen-001" / "workspace" / "candidate" / "linked.txt"
    assert link.is_symlink()


# --- experience store ------------------------------------------------------------------------


def test_run_dir_layout(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    assert summary.run_dir == run_dir
    for relative in (
        "run_meta.json",
        "generations.jsonl",
        "summary.json",
        "evals/gen-000/report.json",
        "evals/gen-000/trials",
        "evals/gen-001/report.json",
        "overseer/gen-001/proposal.json",
        "overseer/gen-001/workspace",
        "heldout/seed/report.json",
        "heldout/final/report.json",
    ):
        assert (run_dir / relative).exists(), relative
    assert {path.name for path in (run_dir / "candidates").iterdir()} == {summary.seed_id, summary.final_id}


def test_seed_snapshot_gets_seed_lineage_and_child_snapshot_gets_overseer_lineage(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    seed = Candidate.load(summary.run_dir / "candidates" / summary.seed_id)
    child = Candidate.load(summary.run_dir / "candidates" / summary.final_id)
    assert seed.id == summary.seed_id
    assert seed.lineage()["origin"] == "seed"
    assert seed.lineage()["parents"] == []
    assert child.lineage() == {"parents": [summary.seed_id], "origin": "improving", "rationale": "fixed count-letter-e"}


def test_seed_with_existing_lineage_keeps_it(tmp_path):
    config = make_config(tmp_path)
    Candidate.load(config.seed_candidate).write_lineage(["older"], "hand-written", "kept")
    summary = run_experiment(config, run_id="r1")
    seed = Candidate.load(summary.run_dir / "candidates" / summary.seed_id)
    assert seed.lineage() == {"parents": ["older"], "origin": "hand-written", "rationale": "kept"}


def test_existing_snapshot_lineage_is_never_overwritten(tmp_path):
    # The null overseer re-proposes the seed; its snapshot must keep origin "seed".
    summary = run(tmp_path, overseer_kind="null", generations=2)
    seed = Candidate.load(summary.run_dir / "candidates" / summary.seed_id)
    assert seed.lineage()["origin"] == "seed"


def test_generation_rows_have_every_field_and_are_appended_in_order(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), generations=2)
    written = rows(summary)
    assert written == list(summary.generations)
    expected_fields = {
        "generation", "scope", "overseer", "status", "child_id", "child_selection_score", "child_measured_mean",
        "incumbent_before", "incumbent_score_before", "promoted", "reason", "rationale", "error",
        "overseer_cost_usd", "eval_cost_usd", "spent_usd", "citations", "cited_task_ids", "topology",
        "generation_started_at", "generation_ended_at",
    }  # fmt: skip
    for number, row in enumerate(written, start=1):
        assert set(row) == expected_fields
        assert row["generation"] == number
        assert row["overseer"] == "improving"
    assert written[0]["rationale"] == "fixed count-letter-e"
    assert written[0]["child_measured_mean"] == pytest.approx(4 / 6)


def test_summary_json_matches_the_returned_summary(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    on_disk = json.loads((summary.run_dir / "summary.json").read_text())
    assert on_disk == summary.to_dict()
    assert on_disk["run_dir"] == str(summary.run_dir)
    assert on_disk["seed_id"] == summary.seed_id
    assert on_disk["final_id"] == summary.final_id
    assert on_disk["seed_search_score"] == pytest.approx(SEED_SCORE)
    assert on_disk["final_search_score"] == pytest.approx(4 / 6)
    assert on_disk["stopped_reason"] == "completed"
    assert on_disk["total_cost_usd"] == 0.0
    assert len(on_disk["generations"]) == 1
    assert set(on_disk["heldout"]) == {"seed", "final", "skipped_reason"}


def test_run_meta_records_config_versions_and_outcome(tmp_path):
    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["config"]["name"] == "loop-test"
    assert meta["config"]["model"] == {"provider": "scripted", "id": "none", "thinking": None}
    assert meta["run_id"] == "r1"
    assert meta["stopped_reason"] == "completed"
    assert meta["error"] is None
    assert meta["spent_usd"] == 0.0
    assert meta["started_at"] <= meta["ended_at"]
    assert meta["python_version"]
    assert meta["platform"]
    assert "git_commit" in meta
    assert meta["seed_id"] == summary.seed_id


def test_run_meta_is_written_even_when_the_run_crashes(tmp_path):
    config = make_config(tmp_path, overseer_kind=fixture("CrashingOverseer"))
    with pytest.raises(RuntimeError, match="overseer exploded"):
        run_experiment(config, run_id="r1")
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    meta = json.loads((run_dir / "run_meta.json").read_text())
    assert "overseer exploded" in meta["error"]
    assert meta["stopped_reason"] is None
    assert meta["ended_at"]
    # The temp workspace is still cleaned up, and what the overseer wrote is kept for the record.
    [workspace] = loop_fixtures.CrashingOverseer.workspaces
    assert not workspace.exists()
    assert (run_dir / "overseer" / "gen-001" / "workspace" / "partial.txt").is_file()


def test_default_run_id_is_a_utc_timestamp(tmp_path):
    summary = run_experiment(make_config(tmp_path, generations=0))
    assert len(summary.run_dir.name) == len("20261019-120000")
    assert summary.run_dir.name[8] == "-"
    assert summary.run_dir.name.replace("-", "").isdigit()


# --- configuration errors, raised before anything is spent ------------------------------------


def assert_nothing_evaluated(tmp_path: Path) -> None:
    assert not list((tmp_path / "out").rglob("evals"))
    assert not list((tmp_path / "out").rglob("report.json"))


def test_overlapping_splits_raise_before_any_evaluation(tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "candidate.toml").write_text('schema_version = 1\nagent = "scripted"\n')
    (seed / "responses.toml").write_text('default = "ok"\n')
    with pytest.raises(LoopError, match="shared"):
        run(tmp_path, suite_name=fixture("OverlappingSuite"))
    assert_nothing_evaluated(tmp_path)


def test_empty_search_split_raises(tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "candidate.toml").write_text('schema_version = 1\nagent = "scripted"\n')
    (seed / "responses.toml").write_text('default = "ok"\n')
    with pytest.raises(LoopError, match="search"):
        run(tmp_path, suite_name=fixture("EmptySearchSuite"))
    assert_nothing_evaluated(tmp_path)


def test_invalid_seed_raises_with_its_problems(tmp_path):
    config = make_config(tmp_path)
    (config.seed_candidate / "responses.toml").write_text("not = = toml\n")
    with pytest.raises(LoopError, match="responses.toml"):
        run_experiment(config, run_id="r1")
    assert_nothing_evaluated(tmp_path)


def test_existing_run_dir_raises_so_runs_never_mix(tmp_path):
    config = make_config(tmp_path, generations=0)
    run_experiment(config, run_id="same")
    with pytest.raises(LoopError, match="already exists"):
        run_experiment(config, run_id="same")


@pytest.mark.parametrize("run_id", ["", "..", "a/b", "../escape"])
def test_unsafe_run_id_raises(tmp_path, run_id):
    with pytest.raises(LoopError, match="run id"):
        run_experiment(make_config(tmp_path), run_id=run_id)
    assert not (tmp_path / "out").exists()


# --- snapshot integrity ----------------------------------------------------------------------


def test_overseer_is_briefed_with_a_copy_so_it_cannot_alter_the_incumbent_snapshot(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("TamperingOverseer"))
    snapshot = Candidate.load(summary.run_dir / "candidates" / summary.seed_id)
    assert snapshot.id == summary.seed_id
    # The untouched scripted seed answers no held-out task; forged answers would score 1.0.
    assert summary.heldout["seed"]["selection_score"] == 0.0


def test_brief_points_outside_the_run_dir_at_copies_of_the_incumbent_and_its_evidence(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    for path in (brief.incumbent.root, brief.incumbent_report, brief.evidence_dir):
        assert not Path(path).resolve().is_relative_to(summary.run_dir)
    assert brief.incumbent.id == summary.seed_id


def test_a_snapshot_edited_on_disk_is_refused_before_it_is_evaluated_again(tmp_path):
    seed_id = Candidate.load(EXACT_SEED).id
    target = tmp_path / "out" / "loop-test" / "r1" / "candidates" / seed_id
    with pytest.raises(LoopError, match="changed on disk"):
        run(tmp_path, overseer_kind=fixture("TargetedTamperOverseer"), overseer_settings={"target": str(target)})


# --- budget estimates ------------------------------------------------------------------------

COST_PER_TRIAL = 0.01
SEARCH_EVAL_COST = 6 * COST_PER_TRIAL  # six search tasks, one trial each
HELDOUT_EVAL_COST = 4 * COST_PER_TRIAL


def seed_with_agent(tmp_path: Path, agent: str) -> None:
    """Copy the scripted seed, naming a fixture adapter by import path (its `name`)."""
    seed = tmp_path / "seed"
    shutil.copytree(EXACT_SEED, seed)
    manifest = seed / "candidate.toml"
    manifest.write_text(manifest.read_text().replace('agent = "scripted"', f'agent = "{agent}"'))


def costly_config(tmp_path: Path, **overrides: Any) -> ExperimentConfig:
    seed_with_agent(tmp_path, fixture("CostlyScriptedAdapter"))
    overrides.setdefault("agent_settings", {"cost_per_trial": COST_PER_TRIAL})
    return make_config(tmp_path, **overrides)


def test_a_generation_is_not_started_when_its_estimated_cost_would_break_the_cap(tmp_path):
    config = costly_config(tmp_path, max_usd=SEARCH_EVAL_COST * 1.5, generations=3)
    summary = run_experiment(config, run_id="r1")
    assert summary.stopped_reason == "budget"
    assert summary.generations == ()
    assert not (summary.run_dir / "overseer").exists()
    assert summary.total_cost_usd <= config.max_usd


def test_a_child_is_not_evaluated_when_the_overseer_left_too_little_budget(tmp_path):
    # Room for the seed and one more search evaluation, but the overseer spends most of it.
    config = costly_config(
        tmp_path,
        max_usd=SEARCH_EVAL_COST * 2 + 0.01,
        overseer_kind=fixture("ExpensiveOverseer"),
        overseer_settings={"cost": 0.05},
        generations=3,
    )
    summary = run_experiment(config, run_id="r1")
    [row] = summary.generations
    assert row["status"] == "over_budget"
    assert row["eval_cost_usd"] == 0.0
    assert summary.stopped_reason == "budget"
    assert not (summary.run_dir / "evals" / "gen-001").exists()


def test_held_out_is_skipped_when_its_estimated_cost_would_break_the_cap(tmp_path):
    config = costly_config(tmp_path, max_usd=SEARCH_EVAL_COST + HELDOUT_EVAL_COST / 2, generations=0)
    summary = run_experiment(config, run_id="r1")
    assert summary.heldout["seed"] is None
    assert "budget" in summary.heldout["skipped_reason"]
    assert summary.total_cost_usd <= config.max_usd


def test_held_out_runs_when_the_estimate_fits(tmp_path):
    config = costly_config(tmp_path, max_usd=SEARCH_EVAL_COST + HELDOUT_EVAL_COST + 0.01, generations=0)
    summary = run_experiment(config, run_id="r1")
    assert summary.heldout["seed"] is not None
    assert summary.total_cost_usd == pytest.approx(SEARCH_EVAL_COST + HELDOUT_EVAL_COST)


# --- temp dir guard --------------------------------------------------------------------------


def test_a_temp_dir_inside_a_git_checkout_is_refused_before_anything_runs(tmp_path, monkeypatch):
    repo = tmp_path / "some-repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "tmp").mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(repo / "tmp"))
    with pytest.raises(LoopError, match="git checkout"):
        run(tmp_path)
    assert_nothing_evaluated(tmp_path)


def test_run_meta_records_whether_the_checkout_had_uncommitted_changes(tmp_path):
    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["git_dirty"] in (True, False, None)  # None only when git is unavailable


def test_run_meta_records_the_process_so_a_killed_run_can_be_told_from_a_live_one(tmp_path):
    import os
    import socket

    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["process"] == {"pid": os.getpid(), "hostname": socket.gethostname()}


# --- aborted evaluations ---------------------------------------------------------------------


def test_run_meta_records_the_spend_of_an_evaluation_aborted_midway(tmp_path):
    seed_with_agent(tmp_path, fixture("InterruptingScriptedAdapter"))
    config = make_config(
        tmp_path, agent_settings={"cost_per_trial": COST_PER_TRIAL, "interrupt_on_run": 3}, concurrency=1
    )
    with pytest.raises(KeyboardInterrupt):
        run_experiment(config, run_id="r1")
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    finished = len(list((run_dir / "evals" / "gen-000" / "trials").rglob("outcome.json")))
    assert 2 <= finished < 6, "queued trials kept running after the interrupt"
    meta = json.loads((run_dir / "run_meta.json").read_text())
    assert "KeyboardInterrupt" in meta["error"]
    assert meta["spent_usd"] == pytest.approx(COST_PER_TRIAL * finished)


def test_finished_evaluations_are_counted_once(tmp_path):
    config = costly_config(tmp_path, generations=1, max_usd=10.0)
    summary = run_experiment(config, run_id="r1")
    [row] = summary.generations
    assert row["eval_cost_usd"] == pytest.approx(SEARCH_EVAL_COST)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    # seed search + child search + seed held-out (the null control's final is the seed)
    assert meta["spent_usd"] == pytest.approx(summary.total_cost_usd) == pytest.approx(
        2 * SEARCH_EVAL_COST + HELDOUT_EVAL_COST
    )


# --- evidence the overseer is briefed with ---------------------------------------------------


@pytest.fixture
def restore_permissions(tmp_path):
    """The littering agent leaves chmod-000 directories; pytest can't clean those up."""
    yield
    for directory in tmp_path.rglob("locked"):
        directory.chmod(0o700)


def test_special_and_unreadable_files_in_trial_workdirs_are_skipped_and_listed(tmp_path, restore_permissions):
    seed_with_agent(tmp_path, fixture("LitteringScriptedAdapter"))
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"), generations=1)
    assert summary.stopped_reason == "completed"
    assert summary.heldout["seed"] is not None
    [note] = loop_fixtures.RecordingOverseer.skipped_notes
    assert note is not None
    for name in ("pipe", "unreadable.txt", "locked"):
        assert f"/workdir/{name}:" in note
    assert str(summary.run_dir) not in note
    archived = summary.run_dir / "overseer" / "gen-001" / "workspace" / "context" / "evidence"
    assert (archived / "SKIPPED FILES.txt").is_file()


def test_clean_evidence_has_no_skipped_files_note(tmp_path):
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    assert loop_fixtures.RecordingOverseer.skipped_notes == [None]


def test_brief_carries_no_absolute_paths_into_the_run_dir(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [report] = loop_fixtures.RecordingOverseer.reports
    trial_dirs = [trial["trial_dir"] for task in report["tasks"] for trial in task["trials"]]
    assert all(not Path(path).is_absolute() and path.startswith("trials/") for path in trial_dirs)
    workspace = summary.run_dir / "overseer" / "gen-001" / "workspace"
    for path in workspace.rglob("*"):
        if path.is_file():
            assert str(tmp_path) not in path.read_text(errors="replace"), path


def test_brief_names_where_its_evidence_was_recorded_so_overseers_can_map_trace_paths(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert brief.evidence_origin == summary.run_dir / "evals" / "gen-000" / "trials"


def test_a_fifo_left_in_the_overseer_workspace_does_not_stop_the_run(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("FifoLeavingOverseer"))
    [row] = summary.generations
    assert row["status"] == "evaluated"
    archive = summary.run_dir / "overseer" / "gen-001" / "workspace"
    assert (archive / "candidate" / "candidate.toml").is_file()
    assert not (archive / "pipe").exists()


# --- extensions ------------------------------------------------------------------------------


def test_brief_carries_the_extension_guide_rendered_from_the_adapters_spec(tmp_path):
    seed_with_agent(tmp_path, fixture("ExtensionScriptedAdapter"))
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert brief.extension_guide == render_extension_guide(loop_fixtures.EXTENSION_SPEC)


def test_brief_extension_guide_is_empty_for_an_adapter_without_extensions(tmp_path):
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert brief.extension_guide == ""


def test_overseer_workspace_holds_the_extension_guide(tmp_path):
    seed_with_agent(tmp_path, fixture("ExtensionScriptedAdapter"))
    summary = run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    archived = summary.run_dir / "overseer" / "gen-001" / "workspace" / "context" / "extensions.md"
    assert archived.read_text() == render_extension_guide(loop_fixtures.EXTENSION_SPEC)


def test_brief_carries_the_adapters_reference_sources(tmp_path):
    seed_with_agent(tmp_path, fixture("ExtensionScriptedAdapter"))
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert brief.reference_dir == loop_fixtures.EXTENSION_SPEC.reference_dir


def test_brief_has_no_reference_sources_for_an_adapter_without_extensions(tmp_path):
    run(tmp_path, overseer_kind=fixture("RecordingOverseer"))
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert brief.reference_dir is None


def test_a_seed_whose_extensions_the_agent_never_loaded_scores_zero_with_harness_load_errors(tmp_path):
    seed_with_agent(tmp_path, fixture("ExtensionScriptedAdapter"))
    (tmp_path / "seed" / "extensions").mkdir()
    (tmp_path / "seed" / "extensions" / "guard.py").write_text("def extension(): ...\n")
    summary = run(tmp_path, generations=0)
    assert summary.seed_search_score == 0.0
    report = json.loads((summary.run_dir / "evals" / "gen-000" / "report.json").read_text())
    trials = [trial for task in report["tasks"] for trial in task["trials"]]
    assert {trial["error_class"] for trial in trials} == {"harness_load_error"}
    assert all(trial["load_report"] is None for trial in trials)


# --- the model gateway -----------------------------------------------------------------------

# A made-up stand-in for the provider key. Never a real key.
PLACEHOLDER_KEY = "sk-placeholder-provider-key-for-loop-tests"
GATEWAY_PRICES = Prices(input=0.05, output=0.40, cache_read=0.005)
_CACHED = CHAT_USAGE["prompt_tokens_details"]["cached_tokens"]
CHAT_COST = GATEWAY_PRICES.cost(Usage(input_tokens=CHAT_USAGE["prompt_tokens"] - _CACHED,
                                      output_tokens=CHAT_USAGE["completion_tokens"], cache_read_tokens=_CACHED))  # fmt: skip


@pytest.fixture
def upstream():
    with FakeOpenAIUpstream() as fake:
        yield fake


def gateway_config(tmp_path: Path, upstream: FakeOpenAIUpstream, **overrides: Any) -> ExperimentConfig:
    seed_with_agent(tmp_path, fixture("GatewayScriptedAdapter"))
    values: dict[str, Any] = dict(model=ModelSpec(provider="openai", id="gpt-5-nano", thinking="low"),
                                  prices=GATEWAY_PRICES, upstream_url=upstream.url)  # fmt: skip
    values.update(overrides)
    return make_config(tmp_path, **values)


def test_a_real_provider_without_its_key_is_a_loop_error_before_the_run_dir_exists(tmp_path, upstream, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(LoopError, match="OPENAI_API_KEY"):
        run_experiment(gateway_config(tmp_path, upstream), run_id="r1")
    assert not (tmp_path / "out").exists()
    assert upstream.requests == []


def test_an_empty_provider_key_is_a_loop_error(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with pytest.raises(LoopError, match="OPENAI_API_KEY"):
        run_experiment(gateway_config(tmp_path, upstream), run_id="r1")
    assert not (tmp_path / "out").exists()


def test_a_real_provider_without_prices_is_a_loop_error(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    with pytest.raises(LoopError, match="prices"):
        run_experiment(gateway_config(tmp_path, upstream, prices=None), run_id="r1")
    assert not (tmp_path / "out").exists()


def test_every_trial_goes_through_one_gateway_and_the_ledger_is_the_spend(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    summary = run_experiment(gateway_config(tmp_path, upstream), run_id="r1")
    ledgers = sorted(summary.run_dir.rglob("gateway.json"))
    endpoints = {json.loads(path.read_text())["base_url"] for path in summary.run_dir.rglob("endpoint.json")}
    assert ledgers and len(ledgers) == len(upstream.requests)
    assert len(endpoints) == 1  # one gateway for the whole run
    assert all(request.headers["authorization"] == f"Bearer {PLACEHOLDER_KEY}" for request in upstream.requests)
    assert summary.total_cost_usd == pytest.approx(len(ledgers) * CHAT_COST)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["spent_usd"] == pytest.approx(len(ledgers) * CHAT_COST)
    assert meta["model_gateway"] == {"key_env": "OPENAI_API_KEY", "upstream_url": upstream.url,
                                     "max_calls_per_trial": 50}  # fmt: skip
    assert summary.seed_search_score == pytest.approx(SEED_SCORE)


def test_no_file_under_the_run_dir_contains_the_provider_key(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    summary = run_experiment(gateway_config(tmp_path, upstream), run_id="r1")
    files = [path for path in summary.run_dir.rglob("*") if path.is_file()]
    assert files
    for path in files:
        assert PLACEHOLDER_KEY.encode() not in path.read_bytes(), path


def test_the_call_limit_comes_from_the_config(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", PLACEHOLDER_KEY)
    summary = run_experiment(gateway_config(tmp_path, upstream, max_model_calls_per_trial=7), run_id="r1")
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["model_gateway"]["max_calls_per_trial"] == 7


def test_a_scripted_run_uses_no_gateway(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["model_gateway"] is None
    assert not list(summary.run_dir.rglob("gateway.json"))


# --- attempt evidence: what earlier children did (tasks/harness2-adoptions.md §1) --------------


def editing(tmp_path: Path, edit: str = "improve", **overrides: Any) -> ExperimentSummary:
    return run(tmp_path, overseer_kind=fixture("EditingRecordingOverseer"), overseer_settings={"edit": edit},
               **overrides)  # fmt: skip


def test_brief_carries_the_children_of_the_last_n_generations(tmp_path):
    editing(tmp_path, generations=3, attempt_evidence_generations=2)
    seen = [[attempt["name"] for attempt in brief] for brief in loop_fixtures.RecordingOverseer.attempts]
    assert seen == [[], ["gen-001"], ["gen-001", "gen-002"]]


def test_older_generations_drop_out_of_the_brief(tmp_path):
    summary = editing(tmp_path, generations=3, attempt_evidence_generations=1)
    seen = [[attempt["name"] for attempt in brief] for brief in loop_fixtures.RecordingOverseer.attempts]
    assert seen == [[], ["gen-001"], ["gen-002"]]
    [third] = loop_fixtures.RecordingOverseer.attempts[2]
    second_row = summary.generations[1]
    assert (third["candidate_id"], third["parent_id"]) == (second_row["child_id"], second_row["incumbent_before"])


def test_history_marks_which_earlier_attempts_are_in_the_workspace(tmp_path):
    # Generation 4 sees only generations 2 and 3's attempts; generation 1's rolled out of the window,
    # so its history entry must say so, or the overseer cites a file that is not there.
    summary = editing(tmp_path, generations=4, attempt_evidence_generations=2)
    in_brief = {attempt["name"] for attempt in loop_fixtures.RecordingOverseer.attempts[3]}
    assert in_brief and "gen-001" not in in_brief
    context = summary.run_dir / "overseer" / "gen-004" / "workspace" / "context"
    history = json.loads((context / "history.json").read_text())
    assert history[0]["generation"] == 1 and history[0]["attempt_dir"] is None
    for row in history:
        name = f"gen-{row['generation']:03d}"
        expected = f"context/attempts/{name}" if name in in_brief else None
        assert row["attempt_dir"] == expected, row
        if expected is not None:
            assert (context.parent / expected / "diff.patch").is_file()


def test_each_attempt_carries_the_childs_diff_against_its_parent(tmp_path):
    editing(tmp_path, generations=2)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    assert "responses.toml" in attempt["diff"]
    assert '+"count-letter-e" = "ANSWER: ' in attempt["diff"]
    assert '-"count-letter-e" = "ANSWER: 7"' in attempt["diff"]
    assert "lineage.json" not in attempt["diff"]


def test_each_attempt_carries_the_childs_report_and_traces_and_its_parents_report(tmp_path):
    summary = editing(tmp_path, generations=2)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    assert attempt["report"] == json.loads((summary.run_dir / "evals" / "gen-001" / "report.json").read_text())
    assert attempt["parent_report"] == json.loads((summary.run_dir / "evals" / "gen-000" / "report.json").read_text())
    assert "count-letter-e/1/outcome.json" in attempt["evidence_files"]


def test_rejected_children_are_attempts_too(tmp_path):
    editing(tmp_path, edit="worsen", generations=2)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    assert attempt["promoted"] is False
    assert '"ANSWER: definitely wrong"' in attempt["diff"]


def test_promoted_children_are_attempts_with_their_parents_report_as_the_before_side(tmp_path):
    summary = editing(tmp_path, generations=2)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    assert attempt["promoted"] is True
    assert attempt["parent_report"]["candidate_id"] == summary.seed_id


def test_children_that_were_not_evaluated_are_not_attempts(tmp_path):
    # The worsening edit repeats while the incumbent stays put, so generations 2 and 3 are duplicates.
    summary = editing(tmp_path, edit="worsen", generations=3)
    assert [row["status"] for row in summary.generations] == ["evaluated", "duplicate", "duplicate"]
    assert [attempt["name"] for attempt in loop_fixtures.RecordingOverseer.attempts[2]] == ["gen-001"]


def test_zero_attempt_generations_gives_todays_brief(tmp_path):
    summary = editing(tmp_path, generations=2, attempt_evidence_generations=0)
    assert [list(brief.attempts) for brief in loop_fixtures.RecordingOverseer.briefs] == [[], []]
    context = summary.run_dir / "overseer" / "gen-002" / "workspace" / "context"
    assert sorted(path.name for path in context.iterdir()) == [
        "evidence", "history.json", "metric.md", "report.json", "selection_rule.md", "suite.md", "valves.md",
    ]  # fmt: skip


def test_the_overseer_workspace_holds_the_attempts(tmp_path):
    summary = editing(tmp_path, generations=2)
    attempt = summary.run_dir / "overseer" / "gen-002" / "workspace" / "context" / "attempts" / "gen-001"
    for name in ("diff.patch", "report.json", "parent_report.json", "attempt.json"):
        assert (attempt / name).is_file(), name
    assert (attempt / "evidence" / "count-letter-e" / "1" / "outcome.json").is_file()


def test_attempt_evidence_never_comes_from_held_out(tmp_path):
    summary = editing(tmp_path, generations=3)
    for brief in loop_fixtures.RecordingOverseer.attempts:
        for attempt in brief:
            assert attempt["report"]["split"] == attempt["parent_report"]["split"] == "search"
            for path in attempt["paths"]:
                assert "heldout" not in Path(path).parts
    for workspace in (summary.run_dir / "overseer").glob("gen-*/workspace"):
        for path in (workspace / "context" / "attempts").rglob("*"):
            if path.is_file():
                content = path.read_text(errors="replace")
                for task_id in EXACT_HELDOUT_IDS:
                    assert task_id not in content, f"{task_id} leaked into {path}"


def test_an_attempt_from_a_held_out_evaluation_is_refused(tmp_path):
    from hive.loop import _check_search_evidence

    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    with pytest.raises(LoopError, match="held-out|search"):
        _check_search_evidence(summary.run_dir / "heldout" / "seed", summary.run_dir)


def test_a_held_out_report_under_evals_is_refused_too(tmp_path):
    from hive.loop import _check_search_evidence

    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    forged = summary.run_dir / "evals" / "gen-099"
    shutil.copytree(summary.run_dir / "heldout" / "seed", forged)
    with pytest.raises(LoopError, match="heldout"):
        _check_search_evidence(forged, summary.run_dir)
    _check_search_evidence(summary.run_dir / "evals" / "gen-001", summary.run_dir)  # the real one passes


def test_attempt_traces_over_the_byte_cap_are_left_out_with_a_note(tmp_path):
    summary = editing(tmp_path, generations=2, attempt_evidence_max_bytes=0)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    assert attempt["evidence_files"] is None
    assert attempt["diff"] and attempt["report"]
    copied = summary.run_dir / "overseer" / "gen-002" / "workspace" / "context" / "attempts" / "gen-001"
    assert not (copied / "evidence").exists()
    assert "attempt_evidence_max_bytes" in (copied / "attempt.json").read_text()


def test_the_byte_cap_keeps_the_most_recent_attempts_traces(tmp_path):
    # Trial files vary by a few bytes between runs (timings), so the cap is one and a half
    # attempts' worth: room for the newest, not for both.
    measured = editing(tmp_path / "run-a", generations=3)
    newest = sum(path.stat().st_size for path in (measured.run_dir / "evals" / "gen-002" / "trials").rglob("*")
                 if path.is_file())  # fmt: skip
    loop_fixtures.RecordingOverseer.reset()
    editing(tmp_path / "run-b", generations=3, attempt_evidence_max_bytes=newest * 3 // 2)
    older, newer = loop_fixtures.RecordingOverseer.attempts[2]
    assert older["evidence_files"] is None
    assert newer["evidence_files"]


def test_attempts_in_the_workspace_name_no_path_outside_it(tmp_path):
    summary = editing(tmp_path, generations=3)
    workspace = summary.run_dir / "overseer" / "gen-003" / "workspace"
    assert (workspace / "context" / "attempts" / "gen-002" / "evidence").is_dir()
    for path in workspace.rglob("*"):
        if path.is_file():
            assert str(tmp_path) not in path.read_text(errors="replace"), path


# --- evidence citations (tasks/harness2-adoptions.md §3) --------------------------------------

CITED_TRACE = "context/evidence/count-letter-e/1/outcome.json"


def citing(tmp_path: Path, observed: str, **overrides: Any) -> ExperimentSummary:
    settings = {"observed": observed, **overrides.pop("overseer_settings", {})}
    return run(tmp_path, overseer_kind=fixture("CitingOverseer"), overseer_settings=settings, require_citations=True,
               **overrides)  # fmt: skip


def test_a_rationale_that_cites_no_evidence_is_unjustified_and_never_evaluated(tmp_path):
    summary = citing(tmp_path, "The count was wrong.")
    [row] = summary.generations
    assert row["status"] == "unjustified"
    assert "cites no evidence" in row["reason"]
    assert row["eval_cost_usd"] == 0.0
    assert not (summary.run_dir / "evals" / "gen-001").exists()
    assert summary.final_id == summary.seed_id


def test_a_citation_to_a_path_that_does_not_exist_is_unjustified(tmp_path):
    summary = citing(tmp_path, f"See {CITED_TRACE} and context/evidence/no-such-task/1/outcome.json.")
    [row] = summary.generations
    assert row["status"] == "unjustified"
    assert "context/evidence/no-such-task/1/outcome.json does not exist" in row["reason"]


def test_a_citation_outside_context_is_unjustified(tmp_path):
    summary = citing(tmp_path, "See context/evidence/../../candidate/responses.toml")
    assert summary.generations[0]["status"] == "unjustified"
    assert "outside" in summary.generations[0]["reason"]


def test_a_citation_through_a_link_out_of_context_is_unjustified(tmp_path):
    summary = citing(tmp_path, "See context/evidence/escape/responses.toml", overseer_settings={"plant_link": True})
    assert summary.generations[0]["status"] == "unjustified"
    assert "outside context/ through a link" in summary.generations[0]["reason"]


def test_valid_citations_are_evaluated_and_recorded_in_the_generation_row(tmp_path):
    summary = citing(tmp_path, f"Wrong count in {CITED_TRACE}:1-3; no answer in context/evidence/weekday-offset/1.")
    [row] = summary.generations
    assert row["status"] == "evaluated"
    assert row["citations"] == [f"{CITED_TRACE}:1-3", "context/evidence/weekday-offset/1"]
    assert row["cited_task_ids"] == ["count-letter-e", "weekday-offset"]


def test_citations_into_earlier_attempts_count(tmp_path):
    attempt_trace = "context/attempts/gen-001/evidence/weekday-offset/1/outcome.json"
    summary = citing(tmp_path, [f"See {CITED_TRACE}", f"Before and after: {attempt_trace}"], generations=2)
    first, second = summary.generations
    assert first["status"] == second["status"] == "evaluated"
    assert second["citations"] == [attempt_trace]
    assert second["cited_task_ids"] == ["weekday-offset"]


def test_the_null_control_needs_no_citations(tmp_path):
    summary = run(tmp_path, overseer_kind="null", require_citations=True)
    assert summary.generations[0]["status"] == "evaluated"
    assert summary.generations[0]["citations"] == []


def test_the_brief_states_the_citation_rule_when_it_applies(tmp_path):
    citing(tmp_path, f"See {CITED_TRACE}")
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert "context/evidence/" in brief.selection_rule and "rejected before it is scored" in brief.selection_rule


def test_the_brief_leaves_out_the_citation_rule_when_it_is_off(tmp_path):
    editing(tmp_path)
    [brief] = loop_fixtures.RecordingOverseer.briefs
    assert "citation" not in brief.selection_rule.lower()


@pytest.fixture
def fake_claude_bin(tmp_path) -> str:
    fake = REPO_ROOT / "tests" / "fakes" / "fake_claude.py"
    wrapper = tmp_path / "bin" / "claude"
    wrapper.parent.mkdir()
    wrapper.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(fake))} \"$@\"\n")
    wrapper.chmod(0o755)
    return str(wrapper)


@pytest.mark.parametrize("mode, status", [("edit", "unjustified"), ("edit_citing", "evaluated")])
def test_the_claude_code_overseers_rationale_is_checked_for_citations(tmp_path, monkeypatch, fake_claude_bin, mode,
                                                                      status):  # fmt: skip
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    summary = run(tmp_path, overseer_kind="claude_code", overseer_settings={"claude_bin": fake_claude_bin},
                  require_citations=True)  # fmt: skip
    [row] = summary.generations
    assert row["status"] == status, row["reason"]
    assert row["overseer_cost_usd"] == pytest.approx(0.42)


# --- scoped multi-proposal generations (tasks/harness2-adoptions.md §2) ------------------------

TWO_SCOPES = ("topology", "single_agent")
REMITS = REPO_ROOT / "hive" / "overseers" / "claude_code" / "scopes"


def scoped(tmp_path: Path, edits: dict[str, str] | None = None, **overrides: Any) -> ExperimentSummary:
    settings = {"edit_by_scope": edits or {}, **overrides.pop("overseer_settings", {})}
    overrides.setdefault("overseer_kind", fixture("EditingRecordingOverseer"))
    return run(tmp_path, overseer_settings=settings, scopes=overrides.pop("scopes", TWO_SCOPES), **overrides)


def test_no_scopes_is_one_unscoped_proposal_per_generation(tmp_path):
    summary = editing(tmp_path, generations=2)
    assert [(row["generation"], row["scope"]) for row in summary.generations] == [(1, None), (2, None)]
    assert [brief.scope for brief in loop_fixtures.RecordingOverseer.briefs] == [None, None]
    assert sorted(path.name for path in (summary.run_dir / "overseer").iterdir()) == ["gen-001", "gen-002"]
    assert sorted(path.name for path in (summary.run_dir / "evals").iterdir()) == ["gen-000", "gen-001", "gen-002"]


def test_each_scope_gets_its_own_proposal_workspace_and_remit(tmp_path):
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"})
    assert [brief.scope for brief in loop_fixtures.RecordingOverseer.briefs] == list(TWO_SCOPES)
    workspaces = loop_fixtures.RecordingOverseer.workspaces
    assert len(set(workspaces)) == 2
    remits = {}
    for scope in TWO_SCOPES:
        remit = summary.run_dir / "overseer" / f"gen-001-{scope}" / "workspace" / "context" / "remit.md"
        remits[scope] = remit.read_text()
        assert remits[scope] == (REMITS / f"{scope}.md").read_text()
    assert remits["topology"] != remits["single_agent"]
    assert [(row["generation"], row["scope"]) for row in summary.generations] == [(1, "topology"), (1, "single_agent")]


def test_proposals_in_one_generation_do_not_see_each_other(tmp_path):
    scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"}, generations=2)
    first, second, third, fourth = loop_fixtures.RecordingOverseer.briefs
    assert list(first.history) == list(second.history) == []
    assert [row["scope"] for row in third.history] == [row["scope"] for row in fourth.history] == list(TWO_SCOPES)
    assert first.incumbent.root != second.incumbent.root  # separate bundles


def test_each_distinct_child_is_evaluated_in_its_own_directory(tmp_path):
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"})
    assert [row["status"] for row in summary.generations] == ["evaluated", "evaluated"]
    for row in summary.generations:
        report = json.loads((summary.run_dir / "evals" / f"gen-001-{row['scope']}" / "report.json").read_text())
        assert report["candidate_id"] == row["child_id"]


def test_identical_children_in_one_generation_are_evaluated_once(tmp_path):
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve"})
    first, second = summary.generations
    assert (first["status"], second["status"]) == ("evaluated", "duplicate")
    assert first["child_id"] == second["child_id"]
    assert second["child_selection_score"] == first["child_selection_score"]
    assert "topology" in second["reason"]
    assert second["eval_cost_usd"] == 0.0
    assert not (summary.run_dir / "evals" / "gen-001-single_agent").exists()


def test_the_null_control_with_scopes_scores_its_unchanged_copies_once_per_generation(tmp_path):
    summary = run(tmp_path, overseer_kind="null", scopes=TWO_SCOPES, generations=2)
    assert [row["status"] for row in summary.generations] == ["evaluated", "duplicate"] * 2
    assert {row["child_id"] for row in summary.generations} == {summary.seed_id}
    assert sorted(path.name for path in (summary.run_dir / "evals").iterdir()) == [
        "gen-000", "gen-001-topology", "gen-002-topology",
    ]  # fmt: skip


def test_the_best_eligible_child_of_a_generation_is_promoted(tmp_path):
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve_two"})
    topology, single_agent = summary.generations
    assert topology["child_selection_score"] == pytest.approx(4 / 6)
    assert single_agent["child_selection_score"] == pytest.approx(5 / 6)
    assert (topology["promoted"], single_agent["promoted"]) == (False, True)
    assert "single_agent" in topology["reason"] and "higher" in topology["reason"]
    assert summary.final_id == single_agent["child_id"]


def test_a_tie_between_eligible_children_goes_to_the_earlier_scope(tmp_path):
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"})
    topology, single_agent = summary.generations
    assert topology["child_selection_score"] == single_agent["child_selection_score"]
    assert (topology["promoted"], single_agent["promoted"]) == (True, False)
    assert summary.final_id == topology["child_id"]


def test_the_brief_says_how_several_proposals_are_judged(tmp_path):
    scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"})
    for brief in loop_fixtures.RecordingOverseer.briefs:
        assert "2 proposals" in brief.selection_rule


def test_next_generation_sees_every_child_of_the_last_as_an_attempt(tmp_path):
    scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"}, generations=2)
    third = loop_fixtures.RecordingOverseer.attempts[2]
    assert [attempt["name"] for attempt in third] == ["gen-001-topology", "gen-001-single_agent"]


def test_only_as_many_scopes_are_proposed_as_their_evaluations_fit(tmp_path):
    config = costly_config(tmp_path, max_usd=SEARCH_EVAL_COST * 2 + 0.001, overseer_kind=fixture("EditingRecordingOverseer"),
                           overseer_settings={"edit_by_scope": {"single_agent": "improve_second"}}, scopes=TWO_SCOPES)  # fmt: skip
    summary = run_experiment(config, run_id="r1")
    topology, single_agent = summary.generations
    assert topology["status"] == "evaluated"
    assert single_agent["status"] == "over_budget"
    assert "not proposed" in single_agent["reason"]
    assert single_agent["child_id"] is None
    assert len(loop_fixtures.RecordingOverseer.briefs) == 1
    assert summary.stopped_reason == "budget"
    assert summary.total_cost_usd <= config.max_usd


def test_a_child_that_no_longer_fits_after_the_proposals_is_not_evaluated(tmp_path):
    # Both evaluations fit before proposing, but the two proposals' own cost leaves room for one.
    config = costly_config(tmp_path, max_usd=SEARCH_EVAL_COST * 3 + 0.001, overseer_kind=fixture("EditingRecordingOverseer"),
                           overseer_settings={"edit_by_scope": {"single_agent": "improve_second"}, "cost": 0.03},
                           scopes=TWO_SCOPES)  # fmt: skip
    summary = run_experiment(config, run_id="r1")
    topology, single_agent = summary.generations
    assert (topology["status"], single_agent["status"]) == ("evaluated", "over_budget")
    assert single_agent["child_id"] is not None
    assert not (summary.run_dir / "evals" / "gen-001-single_agent").exists()
    assert summary.stopped_reason == "budget"
    assert summary.total_cost_usd <= config.max_usd


def test_scopes_for_an_overseer_that_cannot_take_them_are_refused_before_any_spend(tmp_path):
    with pytest.raises(LoopError, match="scopes"):
        run(tmp_path, overseer_kind=fixture("ImprovingOverseer"), scopes=TWO_SCOPES)
    assert not (tmp_path / "out").exists()


def test_a_scope_the_overseer_has_no_remit_for_is_refused_before_any_spend(tmp_path):
    with pytest.raises(LoopError, match="no-such-scope"):
        run(tmp_path, overseer_kind=fixture("RecordingOverseer"), scopes=("topology", "no-such-scope"))
    assert not (tmp_path / "out").exists()


# --- team runs: topology, arms, runtime files, scope enforcement (pi-team-topologies step 10) ---


def test_describe_topology_written_to_lineage_and_row(tmp_path):
    seed_with_agent(tmp_path, fixture("TeamScriptedAdapter"))
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    topology = loop_fixtures.TeamScriptedAdapter.topology
    seed = Candidate.load(summary.run_dir / "candidates" / summary.seed_id)
    child = Candidate.load(summary.run_dir / "candidates" / summary.final_id)
    assert seed.lineage()["topology"] == topology
    assert child.lineage()["topology"] == topology
    assert child.lineage()["origin"] == "improving"
    [row] = rows(summary)
    assert row["topology"] == topology


def test_rows_have_no_topology_for_an_adapter_that_describes_none(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    [row] = rows(summary)
    assert row["topology"] is None
    assert "topology" not in Candidate.load(summary.run_dir / "candidates" / summary.final_id).lineage()


def test_arm_recorded_in_run_meta_and_summary(tmp_path):
    summary = run(tmp_path, arm="fixed:manager-worker")
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["arm"] == "fixed:manager-worker"
    assert meta["config"]["arm"] == "fixed:manager-worker"
    assert json.loads((summary.run_dir / "summary.json").read_text())["arm"] == "fixed:manager-worker"
    assert summary.arm == "fixed:manager-worker"


def test_arm_is_null_when_the_config_names_none(tmp_path):
    summary = run(tmp_path)
    assert json.loads((summary.run_dir / "run_meta.json").read_text())["arm"] is None
    assert json.loads((summary.run_dir / "summary.json").read_text())["arm"] is None


def test_run_meta_records_team_runtime_hash(tmp_path):
    import hashlib

    from hive.agents.pi.team import TEAM_RUNTIME

    seed_with_agent(tmp_path, fixture("TeamScriptedAdapter"))
    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    expected = hashlib.sha256(TEAM_RUNTIME.read_bytes()).hexdigest()
    assert meta["agent_runtime_sha256"] == {"hive/agents/pi/team/hive-team.ts": expected}


def test_run_meta_has_no_runtime_hashes_for_an_adapter_without_runtime_files(tmp_path):
    summary = run(tmp_path)
    assert json.loads((summary.run_dir / "run_meta.json").read_text())["agent_runtime_sha256"] == {}


def test_a_scoped_child_editing_outside_its_scope_is_out_of_scope_and_not_evaluated(tmp_path):
    seed_with_agent(tmp_path, fixture("TeamScriptedAdapter"))
    # Both proposals edit responses.toml, which this adapter gives to the topology scope alone.
    summary = scoped(tmp_path, {"topology": "improve", "single_agent": "improve_second"})
    topology, single_agent = summary.generations
    assert topology["status"] == "evaluated"
    assert single_agent["status"] == "out_of_scope"
    assert "responses.toml (modified)" in single_agent["reason"]
    assert single_agent["child_id"] is not None
    assert not (summary.run_dir / "evals" / "gen-001-single_agent").exists()


def test_attempt_evidence_carries_team_traces(tmp_path):
    seed_with_agent(tmp_path, fixture("TeamScriptedAdapter"))
    editing(tmp_path, generations=2)
    [attempt] = loop_fixtures.RecordingOverseer.attempts[1]
    files = attempt["evidence_files"]
    for suffix in ("trace/team/log-main.jsonl", "trace/team_summary.json", "trace/children/worker-0/events.jsonl"):
        assert any(path.endswith(suffix) for path in files), suffix


# --- records for the console (tasks/research-oversight.md, 2026-12-08) -----------------------


def test_proposal_json_records_the_overseer_session_and_keeps_its_stable_keys(tmp_path):
    transcripts = tmp_path / "transcripts"
    summary = run(tmp_path, overseer_kind=fixture("SessionOverseer"), overseer_settings={"transcript_dir": str(transcripts)})
    record = summary.run_dir / "overseer" / "gen-001"
    proposal = json.loads((record / "proposal.json").read_text())
    assert {"rationale", "cost_usd", "error"} <= proposal.keys()
    assert proposal["session_id"] == "session-1"
    assert proposal["duration_s"] == 12.5
    assert proposal["num_turns"] == 4
    assert proposal["usage"]["output_tokens"] == 20
    assert proposal["transcript"] == "transcript.jsonl"
    assert (record / "transcript.jsonl").read_text() == (transcripts / "session-1.jsonl").read_text()
    assert not (record / "transcript.MISSING").exists()


def test_a_missing_overseer_transcript_leaves_a_note_and_the_run_goes_on(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("SessionOverseer"))
    record = summary.run_dir / "overseer" / "gen-001"
    assert summary.stopped_reason == "completed"
    assert not (record / "transcript.jsonl").exists()
    assert "no transcript in this fixture" in (record / "transcript.MISSING").read_text()
    assert json.loads((record / "proposal.json").read_text())["transcript"] is None


def test_an_overseer_without_a_session_gets_null_session_keys_and_a_missing_note(tmp_path):
    summary = run(tmp_path, overseer_kind="null")
    record = summary.run_dir / "overseer" / "gen-001"
    proposal = json.loads((record / "proposal.json").read_text())
    assert proposal["session_id"] is None and proposal["usage"] is None and proposal["duration_s"] is None
    assert "null" in (record / "transcript.MISSING").read_text()


def test_each_child_snapshot_holds_its_diff_against_its_parent_and_the_seed_none(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    child = summary.run_dir / "candidates" / summary.final_id
    assert summary.final_id != summary.seed_id
    patch = (child / "diff_vs_parent.patch").read_text()
    assert "--- a/responses.toml" in patch and "+++ b/responses.toml" in patch
    assert not (summary.run_dir / "candidates" / summary.seed_id / "diff_vs_parent.patch").exists()
    assert Candidate.load(child).id == summary.final_id  # the patch is not part of the candidate


def test_events_jsonl_logs_the_run_as_it_happens(tmp_path):
    summary = run(tmp_path, overseer_kind=fixture("ImprovingOverseer"))
    events = [json.loads(line) for line in (summary.run_dir / "events.jsonl").read_text().splitlines()]
    kinds = [event["kind"] for event in events]
    assert kinds == ["run_start", "eval_start", "eval_done", "generation_start", "proposal_done", "eval_start",
                     "eval_done", "decision", "eval_start", "eval_done", "heldout_done",
                     "eval_start", "eval_done", "heldout_done", "run_end"]  # fmt: skip
    assert all("ts" in event and "generation" in event for event in events)
    decision = next(event for event in events if event["kind"] == "decision")
    assert decision["generation"] == 1 and decision["promoted"] is True and decision["child_id"] == summary.final_id
    assert events[-1]["stopped_reason"] == "completed"


def test_a_failed_run_logs_an_error_event(tmp_path):
    with pytest.raises(RuntimeError):
        run(tmp_path, overseer_kind=fixture("CrashingOverseer"))
    run_dir = tmp_path / "out" / "loop-test" / "r1"
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    assert events[-1]["kind"] == "error"
    assert "overseer exploded" in events[-1]["error"]


def test_run_meta_spend_and_generation_times_are_live(tmp_path):
    loop_fixtures.MetaReadingOverseer.seen = []
    summary = run(tmp_path, overseer_kind=fixture("MetaReadingOverseer"), overseer_settings={"cost": 0.25},
                  generations=2)  # fmt: skip
    first, second = loop_fixtures.MetaReadingOverseer.seen
    assert first["spent_usd"] == 0.0 and second["spent_usd"] == pytest.approx(0.25)
    assert [entry["generation"] for entry in first["generation_times"]] == [1]
    assert first["generation_times"][0]["ended_at"] is None
    assert second["generation_times"][0]["ended_at"] is not None
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert [entry["generation"] for entry in meta["generation_times"]] == [1, 2]
    rows = [json.loads(line) for line in (summary.run_dir / "generations.jsonl").read_text().splitlines()]
    assert rows[0]["generation_started_at"] == meta["generation_times"][0]["started_at"]
    assert rows[0]["generation_ended_at"] == meta["generation_times"][0]["ended_at"]
