"""The run console: the One run ("climb") view built from a run directory, null pairing, the run list,
the HTTP server and `hive console`.

Fixture runs are written by tests/console_fixtures.py in the loop's own file shapes; one test reads a
real dry run written by `hive run`, so the reader can't drift from the writer unnoticed.
"""

from __future__ import annotations

import datetime
import http.client
import json
import threading
from pathlib import Path

import pytest

from console_fixtures import ERRORED, T0, WAITING, RunBuilder, write_noise
from hive.cli import main
from hive.console.climb import build_climb
from hive.console.runs import list_runs
from hive.console.server import make_server
from hive.console.settings import POLL_INTERVAL_S, STALE_AFTER_S
from hive.console.store import ConsoleError

REPO_ROOT = Path(__file__).resolve().parents[1]
DRYRUN_PYTHON = REPO_ROOT / "experiments" / "dryrun-python-functions.toml"
TASKS = ("alpha", "beta", "gamma")
SOON = T0 + datetime.timedelta(minutes=5)  # "now" for a live run: well inside STALE_AFTER_S


def seed_rewards(*values: float) -> dict[str, list[float]]:
    return {task: [value, value] for task, value in zip(TASKS, values)}


def climbed_run(experience: Path, experiment: str = "pi-bug-fix", run_id: str = "20261205-141502", **config) -> RunBuilder:
    """A finished three-generation climb: rejected, promoted, rejected-unscored."""
    run = RunBuilder(experience, experiment, run_id, **config)
    run.evaluation("gen-000", seed_rewards(0.5, 0.5, 0.5))  # seed 0.5
    run.proposal("gen-001", rationale="Restate the symptom first")
    run.evaluation("gen-001", seed_rewards(0.5, 0.5, 0.6), candidate_id="child001")
    run.row(1, child_id="child001", score=0.5333, rationale="Restate the symptom first")
    run.proposal("gen-002", rationale="## Observed\nRead every source file before the first edit\nmore")
    run.evaluation("gen-002", seed_rewards(0.6, 0.6, 0.6), candidate_id="child002")
    run.row(2, child_id="child002", score=0.6, promoted=True, rationale="## Observed\nRead every source file before the first edit\nmore",
            citations=["context/evidence/trials/alpha/1/trace"])  # fmt: skip
    run.proposal("gen-003", rationale="Guess")
    run.row(3, child_id="child003", score=None, status="unjustified", rationale="Guess", eval_cost=0.0,
            reason="the rationale cites no existing evidence; not evaluated")  # fmt: skip
    return run


def proposal(view, generation, scope=None):
    return next(p for p in view["proposals"] if p["generation"] == generation and p["scope"] == scope)


# --- the climb of a finished run ---------------------------------------------------------------


def test_finished_run_reports_completed_state_and_its_settings(tmp_path):
    run = climbed_run(tmp_path)
    run.finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["state"]["kind"] == "completed"
    assert view["live"] is None
    settings = view["settings"]
    assert settings["model"] == "openai/gpt-5-nano (thinking low)"
    assert settings["agent"] == "pi"
    assert settings["search_tasks"] == 3
    assert settings["trials_per_task"] == 2
    assert settings["promotion_margin"] == 0.05
    assert settings["generations"] == 3
    assert settings["execution"] == {"backend": "docker", "isolated": True}
    assert settings["git_commit"] == "c3ed484aa0" and settings["git_dirty"] is True


def test_incumbent_steps_up_only_at_a_promotion(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    steps = [(point["generation"], point["candidate_id"], round(point["score"], 4)) for point in view["incumbent"]]
    assert steps == [(0, "d8bf42183cfe7718", 0.5), (1, "d8bf42183cfe7718", 0.5), (2, "child002", 0.6),
                     (3, "child002", 0.6)]  # fmt: skip


def test_each_proposal_carries_the_bar_it_had_to_clear(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert proposal(view, 1)["bar"] == pytest.approx(0.55)
    assert proposal(view, 3)["bar"] == pytest.approx(0.65)


def test_decisions_are_labelled_in_words(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert proposal(view, 1)["decision"] == {"kind": "rejected", "label": "Rejected, under the bar"}
    assert proposal(view, 2)["decision"] == {"kind": "promoted", "label": "Promoted"}
    assert proposal(view, 3)["decision"] == {"kind": "not_scored", "label": "Not scored: cites no evidence"}


def test_a_child_below_the_seed_is_labelled_so(tmp_path):
    run = RunBuilder(tmp_path, "pi-bug-fix", "r1")
    run.evaluation("gen-000", seed_rewards(0.5, 0.5, 0.5))
    run.row(1, child_id="c1", score=0.4,
            reason="rejected (child does not beat the incumbent by more than the margin and scores below the seed): x")  # fmt: skip
    view = build_climb(tmp_path, "pi-bug-fix", "r1", now=SOON)
    assert proposal(view, 1)["decision"]["label"] == "Rejected, under the bar and below the seed"


def test_unscored_proposals_stay_in_the_list_without_a_score(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    unscored = proposal(view, 3)
    assert unscored["score"] is None
    assert unscored["status"] == "unjustified"


def test_proposal_summary_is_the_first_line_of_prose_in_the_rationale(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    second = proposal(view, 2)
    assert second["summary"] == "Read every source file before the first edit"
    assert second["rationale"].startswith("## Observed")
    assert second["citations"] == ["context/evidence/trials/alpha/1/trace"]
    assert second["record_dir"] == "overseer/gen-002"
    assert second["eval_dir"] == "evals/gen-002"
    assert proposal(view, 3)["eval_dir"] is None


def test_seed_point_comes_from_the_seed_evaluation(tmp_path):
    climbed_run(tmp_path).finish()
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["seed"]["candidate_id"] == "d8bf42183cfe7718"
    assert view["seed"]["score"] == pytest.approx(0.5)


def test_finished_run_budget_uses_the_recorded_total(tmp_path):
    run = climbed_run(tmp_path)
    run.finish(spent_usd=2.0)
    budget = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["budget"]
    assert budget["spent_usd"] == pytest.approx(2.0)
    assert budget["cap_usd"] == 8.0
    assert budget["overseer_usd"] == pytest.approx(1.5)
    assert budget["evaluation_usd"] == pytest.approx(0.5)
    assert budget["n_proposals"] == 3
    assert budget["n_trials"] == 18


def test_run_stopped_on_budget_says_so(tmp_path):
    climbed_run(tmp_path).finish(stopped_reason="budget")
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["state"]["kind"] == "budget"


def test_failed_run_shows_its_error(tmp_path):
    run = RunBuilder(tmp_path, "pi-bug-fix", "r1")
    run.evaluation("gen-000", seed_rewards(0.5, 0.5, 0.5))
    run.fail("LoopError('snapshot changed on disk')")
    view = build_climb(tmp_path, "pi-bug-fix", "r1", now=SOON)
    assert view["state"]["kind"] == "failed"
    assert view["state"]["error"] == "LoopError('snapshot changed on disk')"
    assert view["live"] is None


def test_scoped_children_of_one_generation_are_listed_apart(tmp_path):
    run = RunBuilder(tmp_path, "pi-bug-fix", "r1", scopes=["topology", "prompt"])
    run.evaluation("gen-000", seed_rewards(0.5, 0.5, 0.5))
    run.row(1, child_id="c1", score=0.52, scope="topology")
    run.row(1, child_id="c2", score=0.6, scope="prompt", promoted=True)
    view = build_climb(tmp_path, "pi-bug-fix", "r1", now=SOON)
    assert proposal(view, 1, "topology")["record_dir"] == "overseer/gen-001-topology"
    assert proposal(view, 1, "prompt")["decision"]["kind"] == "promoted"
    assert view["incumbent"][-1]["candidate_id"] == "c2"


# --- the live phases ----------------------------------------------------------------------------


def test_run_scoring_its_seed_shows_seed_progress(tmp_path):
    run = RunBuilder(tmp_path, "pi-bug-fix", "r1")
    run.evaluation("gen-000", {"alpha": [1.0, WAITING], "beta": [WAITING, WAITING]}, report=False)
    view = build_climb(tmp_path, "pi-bug-fix", "r1", now=SOON)
    assert view["state"]["kind"] == "running"
    assert view["live"]["phase"] == "seed"
    evaluation = view["evaluation"]
    assert evaluation["live"] is True
    assert evaluation["done"] == 1
    assert view["seed"]["score"] is None


def test_overseer_still_proposing(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    run.proposal("gen-004", returned=False)
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["live"]["phase"] == "proposing"
    assert view["live"]["generation"] == 4
    assert view["state"]["label"] == "Running, generation 4 of 4: the overseer is proposing"


def test_child_being_evaluated_shows_trials_done_and_waiting(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    run.proposal("gen-004", rationale="Cap test reruns at three", cost_usd=0.7)
    run.evaluation("gen-004", {"alpha": [1.0, 0.5], "beta": [ERRORED, WAITING], "gamma": [WAITING, WAITING]},
                   report=False, cost_per_trial=0.02)  # fmt: skip
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    live = view["live"]
    assert live["phase"] == "evaluating" and live["generation"] == 4
    assert live["proposals"] == [{"scope": None, "summary": "Cap test reruns at three", "cost_usd": 0.7,
                                  "record_dir": "overseer/gen-004"}]  # fmt: skip
    evaluation = view["evaluation"]
    assert evaluation["eval_dir"] == "evals/gen-004"
    assert (evaluation["done"], evaluation["expected"]) == (3, 6)
    assert evaluation["counts"] == {"full": 1, "partial": 1, "zero": 0, "errored": 1, "waiting": 3}
    # Errored trials count 0, as selection counts them (P8).
    assert evaluation["mean_so_far"] == pytest.approx(0.5)
    states = [(cell["task_id"], cell["trial"], cell["state"]) for cell in evaluation["cells"]]
    assert states == [("alpha", 1, "scored"), ("alpha", 2, "scored"), ("beta", 1, "errored"),
                      ("beta", 2, "waiting"), ("gamma", 1, "waiting"), ("gamma", 2, "waiting")]  # fmt: skip


def test_live_spend_adds_the_in_flight_proposal_and_trials(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    run.proposal("gen-004", cost_usd=0.7)
    run.evaluation("gen-004", {"alpha": [1.0, WAITING]}, report=False, cost_per_trial=0.02)
    budget = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["budget"]
    # Overseer: three finished proposals at 0.5 plus the in-flight 0.7. Evaluation: every outcome.json.
    assert budget["overseer_usd"] == pytest.approx(2.2)
    assert budget["evaluation_usd"] == pytest.approx(18 * 0.01 + 0.02)
    assert budget["spent_usd"] == pytest.approx(2.2 + 0.2)
    assert budget["n_proposals"] == 4


def test_generation_evaluated_but_not_yet_decided(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    run.proposal("gen-004")
    run.evaluation("gen-004", seed_rewards(0.7, 0.7, 0.7), candidate_id="child004")
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["live"]["phase"] == "deciding"
    assert view["live"]["score"] == pytest.approx(0.7)


def test_between_generations_the_next_one_is_starting(tmp_path):
    climbed_run(tmp_path, generations=4)
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["live"]["phase"] == "starting"
    assert view["live"]["generation"] == 4


def test_held_out_scoring_after_the_last_generation(tmp_path):
    run = climbed_run(tmp_path)
    run.evaluation("seed", {"delta": [1.0, WAITING]}, report=False, split="heldout", parent="heldout")
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert view["live"]["phase"] == "heldout"
    assert view["evaluation"]["eval_dir"] == "heldout/seed"
    assert view["state"]["label"] == "Running: held-out scoring"


def test_finished_run_shows_its_latest_evaluation_complete(tmp_path):
    climbed_run(tmp_path).finish()
    evaluation = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["evaluation"]
    assert evaluation["live"] is False
    assert evaluation["eval_dir"] == "evals/gen-002"
    assert (evaluation["done"], evaluation["expected"]) == (6, 6)


def test_run_with_no_file_changes_for_a_long_time_is_stalled(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    run.touch_all(T0)
    later = T0 + datetime.timedelta(seconds=STALE_AFTER_S + 60)
    state = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=later)["state"]
    assert state["kind"] == "stalled"
    assert state["idle_s"] == pytest.approx(STALE_AFTER_S + 60)
    assert "may have been killed" in state["label"]


def test_half_written_files_are_skipped_not_fatal(tmp_path):
    run = climbed_run(tmp_path, generations=4)
    with (run.dir / "generations.jsonl").open("a") as handle:
        handle.write('{"generation": 4, "sta')  # the loop's append, caught mid-write
    run.proposal("gen-004")
    run.evaluation("gen-004", {"alpha": [1.0, WAITING]}, report=False)
    (run.dir / "evals" / "gen-004" / "trials" / "alpha" / "2" / "outcome.json").write_text('{"task_id": "al')
    view = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)
    assert [p["generation"] for p in view["proposals"]] == [1, 2, 3]
    assert view["evaluation"]["done"] == 1


# --- noise ----------------------------------------------------------------------------------------


def test_noise_record_that_matches_and_is_covered_by_the_margin(tmp_path):
    climbed_run(tmp_path, promotion_margin=0.06).finish()
    write_noise(tmp_path, "pi-bug-fix", "20261202-100000", suggested_margin=0.058)
    noise = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["noise"]
    assert noise["found"] is True
    assert noise["sd"] == 0.02 and noise["mde"] == 0.055 and noise["suggested_margin"] == 0.058
    assert (noise["n_flipping_tasks"], noise["n_tasks"]) == (7, 30)
    assert noise["covered"] is True
    assert noise["notes"] == []


def test_noise_record_the_margin_does_not_cover(tmp_path):
    climbed_run(tmp_path, promotion_margin=0.05).finish()
    write_noise(tmp_path, "pi-bug-fix", "20261202-100000", suggested_margin=0.07)
    assert build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["noise"]["covered"] is False


def test_noise_record_from_the_null_arm_counts_and_mismatches_are_noted(tmp_path):
    climbed_run(tmp_path).finish()
    write_noise(tmp_path, "pi-bug-fix-null", "20261202-100000", seed_id="other", backend="host")
    noise = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["noise"]
    assert noise["found"] is True
    assert noise["path"] == "pi-bug-fix-null/noise-20261202-100000/noise.json"
    assert len(noise["notes"]) == 2
    assert any("seed" in note for note in noise["notes"]) and any("host" in note for note in noise["notes"])


def test_noise_record_under_other_settings_or_an_old_schema_is_not_matched(tmp_path):
    climbed_run(tmp_path).finish()
    write_noise(tmp_path, "pi-bug-fix", "20261202-100000", trials_per_task=5)
    write_noise(tmp_path, "pi-bug-fix", "20261203-100000", schema_version=1)
    noise = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["noise"]
    assert noise["found"] is False


# --- null pairing ---------------------------------------------------------------------------------


def null_run(experience: Path, run_id: str, started_at: datetime.datetime, scores: list[float], *,
             promoted_at: int | None = None, **config) -> RunBuilder:  # fmt: skip
    run = RunBuilder(experience, "pi-bug-fix-null", run_id, started_at=started_at, overseer_kind="null", **config)
    run.evaluation("gen-000", seed_rewards(0.48, 0.48, 0.48))
    for generation, score in enumerate(scores, 1):
        run.row(generation, child_id=run.seed_id, score=score, promoted=generation == promoted_at,
                rationale="null control: unchanged copy of the incumbent", overseer_cost=0.0)  # fmt: skip
    run.finish()
    return run


def test_null_partner_is_the_matching_run_closest_in_start_time(tmp_path):
    climbed_run(tmp_path).finish()
    null_run(tmp_path, "far", T0 - datetime.timedelta(days=3), [0.5])
    null_run(tmp_path, "near", T0 + datetime.timedelta(minutes=2), [0.47, 0.49, 0.46])
    null_run(tmp_path, "other-model", T0, [0.5], model={"provider": "openai", "id": "gpt-5", "thinking": None})
    null_run(tmp_path, "other-seed", T0, [0.5], seed_id="feedfacefeedface")
    pairing = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["null"]
    assert pairing["role"] == "overseer"
    assert [c["run_id"] for c in pairing["candidates"]] == ["near", "far"]
    chosen = pairing["chosen"]
    assert chosen["run_id"] == "near"
    assert chosen["seed_score"] == pytest.approx(0.48)
    assert [(p["generation"], p["score"], p["promoted"]) for p in chosen["points"]] == [
        (1, 0.47, False), (2, 0.49, False), (3, 0.46, False)]  # fmt: skip


def test_null_partner_can_be_chosen_explicitly(tmp_path):
    climbed_run(tmp_path).finish()
    null_run(tmp_path, "far", T0 - datetime.timedelta(days=3), [0.5, 0.6], promoted_at=2)
    null_run(tmp_path, "near", T0, [0.47])
    chosen = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", null="far", now=SOON)["null"]["chosen"]
    assert chosen["run_id"] == "far"
    assert chosen["points"][1]["promoted"] is True


def test_explicit_null_partner_must_be_a_matching_candidate(tmp_path):
    climbed_run(tmp_path).finish()
    null_run(tmp_path, "other-seed", T0, [0.5], seed_id="feedfacefeedface")
    with pytest.raises(ConsoleError, match="other-seed"):
        build_climb(tmp_path, "pi-bug-fix", "20261205-141502", null="other-seed", now=SOON)


def test_no_null_partner_says_where_it_looked(tmp_path):
    climbed_run(tmp_path).finish()
    pairing = build_climb(tmp_path, "pi-bug-fix", "20261205-141502", now=SOON)["null"]
    assert pairing["chosen"] is None
    assert "pi-bug-fix-null" in pairing["note"]


def test_null_run_opened_alone_links_to_its_overseer_arm(tmp_path):
    climbed_run(tmp_path).finish()
    null_run(tmp_path, "n1", T0, [0.5])
    pairing = build_climb(tmp_path, "pi-bug-fix-null", "n1", now=SOON)["null"]
    assert pairing["role"] == "null"
    assert pairing["chosen"] is None
    assert [(c["experiment"], c["run_id"]) for c in pairing["candidates"]] == [("pi-bug-fix", "20261205-141502")]


# --- names and the run list -----------------------------------------------------------------------


@pytest.mark.parametrize("experiment, run_id", [("..", "x"), ("a/b", "x"), ("pi-bug-fix", "../x"), ("", "x"),
                                                ("pi-bug-fix", ".")])  # fmt: skip
def test_names_that_are_not_one_safe_path_segment_are_refused(tmp_path, experiment, run_id):
    with pytest.raises(ConsoleError):
        build_climb(tmp_path, experiment, run_id, now=SOON)


def test_unknown_run_is_a_console_error(tmp_path):
    with pytest.raises(ConsoleError, match="no run"):
        build_climb(tmp_path, "pi-bug-fix", "nope", now=SOON)


def test_run_list_is_newest_first_and_skips_noise_directories(tmp_path):
    climbed_run(tmp_path).finish()
    null_run(tmp_path, "n1", T0 + datetime.timedelta(hours=1), [0.5])
    write_noise(tmp_path, "pi-bug-fix", "20261202-100000")
    runs = list_runs(tmp_path, now=SOON)
    assert [(r["experiment"], r["run_id"]) for r in runs] == [("pi-bug-fix-null", "n1"),
                                                              ("pi-bug-fix", "20261205-141502")]  # fmt: skip
    first = runs[1]
    assert first["state"]["kind"] == "completed"
    assert first["suite"] == "bug_fix" and first["overseer"] == "claude_code"
    assert first["seed_score"] == pytest.approx(0.5) and first["final_score"] == pytest.approx(0.6)


# --- a real run, as `hive run` writes it ---------------------------------------------------------


def test_a_real_dry_run_reads_cleanly(tmp_path):
    assert main(["run", str(DRYRUN_PYTHON), "--output-dir", str(tmp_path), "--run-id", "t"]) == 0
    view = build_climb(tmp_path, "dryrun-python-functions", "t")
    assert view["state"]["kind"] == "completed"
    assert view["null"]["role"] == "null"
    assert [p["generation"] for p in view["proposals"]] == [1, 2]
    assert view["seed"]["score"] == pytest.approx(view["incumbent"][-1]["score"])
    assert view["evaluation"]["done"] == view["evaluation"]["expected"]
    assert view["settings"]["agent"] == "scripted"
    json.dumps(view)  # everything the page gets is plain JSON


# --- the server -----------------------------------------------------------------------------------


@pytest.fixture
def served(tmp_path):
    climbed_run(tmp_path).finish()
    server = make_server(tmp_path, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def get(port: int, path: str, method: str = "GET", host: str | None = None) -> tuple[int, dict[str, str], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host} if host else {}
    connection.request(method, path, headers=headers)
    response = connection.getresponse()
    return response.status, dict(response.getheaders()), response.read()


def test_server_serves_the_climb_as_json(served):
    status, headers, body = get(served, "/api/runs/pi-bug-fix/20261205-141502")
    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert headers["Cache-Control"] == "no-store"
    view = json.loads(body)
    assert view["run_id"] == "20261205-141502"
    assert view["poll_interval_s"] == POLL_INTERVAL_S


def test_server_lists_runs(served):
    status, _, body = get(served, "/api/runs")
    assert status == 200
    assert json.loads(body)["runs"][0]["run_id"] == "20261205-141502"


def test_server_serves_both_pages_and_their_assets(served):
    for path in ("/", "/runs/pi-bug-fix/20261205-141502", "/static/console.css", "/static/run.js", "/static/runs.js"):
        status, _, body = get(served, path)
        assert status == 200, path
        assert body


@pytest.mark.parametrize("path", ["/api/runs/pi-bug-fix/nope", "/static/../settings.py", "/static/nope.js",
                                  "/api/runs/..%2F..%2Fetc/passwd", "/nothing"])  # fmt: skip
def test_server_answers_404_for_anything_else(served, path):
    status, _, body = get(served, path)
    assert status == 404, path
    assert b"Traceback" not in body


def test_server_answers_400_for_a_bad_null_choice(served):
    status, _, body = get(served, "/api/runs/pi-bug-fix/20261205-141502?null=missing")
    assert status == 400
    assert b"missing" in body


def test_server_refuses_writes(served):
    status, _, _ = get(served, "/api/runs", method="POST")
    assert status in (405, 501)


def test_server_refuses_a_foreign_host_header(served):
    # A page on another site can point a name it controls at 127.0.0.1 (DNS rebinding); the Host header gives it away.
    status, _, _ = get(served, "/api/runs", host="evil.example:80")
    assert status == 403


# --- hive console ----------------------------------------------------------------------------------


def test_console_command_is_listed_in_help(capsys):
    assert main(["console", "--help"]) == 0
    assert "--experience" in capsys.readouterr().out


def test_console_with_a_missing_experience_dir_is_a_user_error(tmp_path, capsys):
    code = main(["console", "--experience", str(tmp_path / "missing"), "--port", "0"])
    assert code == 2
    assert "experience" in capsys.readouterr().err
