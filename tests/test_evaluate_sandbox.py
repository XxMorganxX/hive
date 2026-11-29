"""evaluate() with an execution backend: per-trial sandboxes, egress records, and the host path unchanged.

The backend here is a fake with DockerBackend's interface, so nothing needs Docker.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive.contracts import AgentResult, ModelEndpoint, Usage
from hive.evaluate import EGRESS_FILE, OUTCOME_FILE, EvalReport, EvaluationError, TrialOutcome, evaluate
from hive.sandbox import SandboxError
from hive.sandbox.docker import EgressAttempt, EgressRecord
from test_evaluate import (  # noqa: F401  (candidate and upstream are fixtures)
    GATEWAY_MODEL,
    MODEL,
    FakeAdapter,
    FakeSuite,
    candidate,
    completed,
    make_gateway,
    model_call,
    only_trial,
    search_task,
    upstream,
)

RELAY_URL = "http://hive-egress:8080/v1"


class FakeTrial:
    def __init__(self, backend: FakeBackend, endpoint: ModelEndpoint | None):
        self.backend = backend
        self.real_endpoint = endpoint
        self.endpoint = None if endpoint is None else ModelEndpoint(base_url=RELAY_URL, api_key=endpoint.api_key)
        self.closed = False

    def close(self) -> EgressRecord:
        self.closed = True
        self.backend.events.append("trial_closed")
        return self.backend.egress


class FakeBackend:
    kind = "docker"

    def __init__(self, egress: EgressRecord | None = None, open_error: Exception | None = None):
        self.egress = egress or EgressRecord(total=0, attempts=())
        self.open_error = open_error
        self.trials: list[FakeTrial] = []
        self.events: list[str] = []

    def open_trial(self, endpoint):
        if self.open_error is not None:
            raise self.open_error
        trial = FakeTrial(self, endpoint)
        self.trials.append(trial)
        self.events.append("trial_opened")
        return trial


class SandboxedAgent:
    def __init__(self, behavior=None):
        self.calls: list[dict] = []
        self.behavior = behavior or (lambda **kwargs: completed())

    def run(self, task, workdir, trace_dir, endpoint=None, sandbox=None):
        self.calls.append({"task": task.id, "endpoint": endpoint, "sandbox": sandbox})
        assert sandbox is not None and not sandbox.closed, "a sandboxed run gets an open trial sandbox"
        return self.behavior(task=task, workdir=workdir, trace_dir=trace_dir, endpoint=endpoint, sandbox=sandbox)


class SandboxedAdapter(FakeAdapter):
    supports_sandbox = True

    def __init__(self, behavior=None):
        super().__init__()
        self.agent = SandboxedAgent(behavior)
        self.build_sandboxes: list[object] = []

    def build(self, candidate, model, settings, sandbox=None):
        self.build_sandboxes.append(sandbox)
        return self.agent


class SandboxedSuite(FakeSuite):
    def __init__(self, tasks):
        super().__init__(tasks)
        self.sandboxes: list[object] = []

    def use_sandbox(self, sandbox) -> None:
        self.sandboxes.append(sandbox)


def sandboxed_eval(candidate, adapter, tmp_path, backend, *, suite=None, gateway=None, model=MODEL) -> EvalReport:
    return evaluate(candidate, adapter, suite or FakeSuite([search_task("t1")]), "search", model=model,
                    agent_settings={}, trials_per_task=1, out_dir=tmp_path / "out", gateway=gateway,
                    sandbox=backend)  # fmt: skip


def trial_dir(tmp_path: Path) -> Path:
    return tmp_path / "out" / "trials" / "t1" / "1"


def test_build_gets_the_backend_and_each_run_its_own_trial_sandbox(candidate, tmp_path):
    backend = FakeBackend()
    adapter = SandboxedAdapter()
    evaluate(candidate, adapter, FakeSuite([search_task("t1"), search_task("t2")]), "search", model=MODEL,
             agent_settings={}, trials_per_task=2, out_dir=tmp_path / "out", sandbox=backend)  # fmt: skip
    assert adapter.build_sandboxes == [backend]
    sandboxes = [call["sandbox"] for call in adapter.agent.calls]
    assert len(sandboxes) == 4 and len({id(s) for s in sandboxes}) == 4
    assert all(trial.closed for trial in backend.trials)


def test_an_adapter_that_cannot_run_in_a_container_is_refused_before_build(candidate, tmp_path):
    adapter = FakeAdapter()
    with pytest.raises(EvaluationError, match="container"):
        sandboxed_eval(candidate, adapter, tmp_path, FakeBackend())
    assert adapter.build_calls == []


def test_a_suite_that_runs_agent_code_gets_the_backend(candidate, tmp_path):
    backend = FakeBackend()
    suite = SandboxedSuite([search_task("t1")])
    sandboxed_eval(candidate, SandboxedAdapter(), tmp_path, backend, suite=suite)
    assert suite.sandboxes == [backend]


def test_denied_egress_is_recorded_and_flagged_but_the_trial_is_still_scored(candidate, tmp_path):
    egress = EgressRecord(total=3, attempts=(EgressAttempt("CONNECT", "example.com:443"),
                                             EgressAttempt("GET", "http://example.com/rubric"),
                                             EgressAttempt("CONNECT", "example.com:443")))  # fmt: skip
    report = sandboxed_eval(candidate, SandboxedAdapter(), tmp_path, FakeBackend(egress))
    trial = only_trial(report)
    assert trial.status == "scored" and trial.reward == 1.0
    assert trial.egress.denied == 3
    assert trial.egress.targets == ("example.com:443", "http://example.com/rubric")
    assert "egress denied" in trial.detail
    assert EgressRecord.from_dict(json.loads((trial_dir(tmp_path) / EGRESS_FILE).read_text())) == egress
    data = report.to_dict()
    assert data["n_trials_with_denied_egress"] == 1
    assert data["egress_denied_attempts"] == 3
    assert EvalReport.from_dict(json.loads(json.dumps(data))).tasks[0].trials[0].egress == trial.egress


def test_a_clean_sandboxed_trial_records_zero_denials(candidate, tmp_path):
    trial = only_trial(sandboxed_eval(candidate, SandboxedAdapter(), tmp_path, FakeBackend()))
    assert trial.egress.denied == 0 and trial.egress.targets == ()
    assert "egress" not in trial.detail


def test_the_trial_sandbox_is_closed_even_when_the_run_raises(candidate, tmp_path):
    def explode(**kwargs):
        raise KeyboardInterrupt

    backend = FakeBackend()
    with pytest.raises(KeyboardInterrupt):
        sandboxed_eval(candidate, SandboxedAdapter(explode), tmp_path, backend)
    assert backend.trials and all(trial.closed for trial in backend.trials)


def test_a_sandbox_that_cannot_be_set_up_aborts_the_evaluation(candidate, tmp_path):
    with pytest.raises(SandboxError, match="no network"):
        sandboxed_eval(candidate, SandboxedAdapter(), tmp_path, FakeBackend(open_error=SandboxError("no network")))


def test_with_a_gateway_the_agent_gets_the_relay_endpoint_and_the_grant_closes_after_the_sandbox(
    candidate, tmp_path, upstream
):
    backend = FakeBackend()
    seen = {}

    def call_gateway(*, endpoint, sandbox, **kwargs):
        seen["endpoint"] = endpoint
        # The fake relay isn't real, so make the call to the gateway itself with the same token.
        model_call(sandbox.real_endpoint)
        return completed(usage=Usage(input_tokens=1))

    with make_gateway(upstream) as gateway:
        original_close = gateway.close_trial

        def close_trial(key):
            backend.events.append("grant_closed")
            return original_close(key)

        gateway.close_trial = close_trial
        trial = only_trial(sandboxed_eval(candidate, SandboxedAdapter(call_gateway), tmp_path, backend,
                                          gateway=gateway, model=GATEWAY_MODEL))  # fmt: skip
    assert seen["endpoint"].base_url == RELAY_URL
    assert seen["endpoint"].api_key == backend.trials[0].real_endpoint.api_key
    assert backend.events == ["trial_opened", "trial_closed", "grant_closed"]
    assert trial.status == "scored" and trial.gateway.calls == 1


def test_the_gateway_grant_is_closed_when_the_sandbox_cannot_open(candidate, tmp_path, upstream):
    backend = FakeBackend(open_error=SandboxError("docker is down"))
    with make_gateway(upstream) as gateway:
        with pytest.raises(SandboxError):
            sandboxed_eval(candidate, SandboxedAdapter(), tmp_path, backend, gateway=gateway, model=GATEWAY_MODEL)
        assert gateway._trials_by_key == {}


# --- the host path is unchanged ----------------------------------------------------------------


def test_without_a_backend_nothing_new_is_passed_or_written(candidate, tmp_path):
    adapter = FakeAdapter()  # FakeAgent.run takes no sandbox; FakeAdapter.build takes none either
    report = evaluate(candidate, adapter, FakeSuite([search_task("t1")]), "search", model=MODEL, agent_settings={},
                      trials_per_task=1, out_dir=tmp_path / "out")  # fmt: skip
    trial = only_trial(report)
    assert trial.status == "scored" and trial.egress is None
    outcome = json.loads((trial_dir(tmp_path) / OUTCOME_FILE).read_text())
    assert "egress" not in outcome
    assert not (trial_dir(tmp_path) / EGRESS_FILE).exists()
    data = report.to_dict()
    assert "n_trials_with_denied_egress" not in data and "egress_denied_attempts" not in data


def test_an_outcome_without_an_egress_key_loads(candidate, tmp_path):
    trial = only_trial(evaluate(candidate, FakeAdapter(), FakeSuite([search_task("t1")]), "search", model=MODEL,
                                agent_settings={}, trials_per_task=1, out_dir=tmp_path / "out"))  # fmt: skip
    data = trial.to_dict()
    assert "egress" not in data
    assert TrialOutcome.from_dict(data) == trial


def test_an_agent_result_from_a_sandboxed_run_is_checked_like_any_other(candidate, tmp_path):
    bad = lambda **kwargs: AgentResult(status="weird", final_text="", usage=Usage(), wall_clock_s=0.0)  # noqa: E731
    trial = only_trial(sandboxed_eval(candidate, SandboxedAdapter(bad), tmp_path, FakeBackend()))
    assert trial.status == "errored" and trial.error_class == "agent_error"
