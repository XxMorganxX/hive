"""Test doubles for the execution backend, loaded through the registry like any plug-in.

`SandboxedScriptedAdapter` is the scripted adapter declaring `supports_sandbox`, so the loop's
docker wiring can be tested without Docker; `FakeBackend` has DockerBackend's interface and
records what the controller asked of it. Neither runs a container.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hive.agents.scripted.adapter import ScriptedAdapter, ScriptedAgent
from hive.contracts import ModelEndpoint
from hive.sandbox.docker import EgressAttempt, EgressRecord

RELAY_URL = "http://hive-egress:8080/v1"


class FakeTrial:
    def __init__(self, backend: FakeBackend, endpoint: ModelEndpoint | None):
        self.backend = backend
        self.real_endpoint = endpoint
        self.endpoint = None if endpoint is None else ModelEndpoint(base_url=RELAY_URL, api_key=endpoint.api_key)
        self.closed = False

    def close(self) -> EgressRecord:
        self.closed = True
        return self.backend.egress


class FakeBackend:
    kind = "docker"

    def __init__(self, egress: EgressRecord | None = None):
        self.egress = egress or EgressRecord(total=1, attempts=(EgressAttempt("CONNECT", "example.com:443"),))
        self.trials: list[FakeTrial] = []

    def open_trial(self, endpoint: ModelEndpoint | None) -> FakeTrial:
        trial = FakeTrial(self, endpoint)
        self.trials.append(trial)
        return trial

    def record(self) -> dict[str, Any]:
        return {"backend": "docker", "isolated": True, "images": {"hive-test:1": "sha256:test"}}


class _SandboxedScriptedAgent:
    def __init__(self, agent: ScriptedAgent):
        self._agent = agent

    def run(self, task, workdir, trace_dir, endpoint=None, sandbox=None):
        assert sandbox is not None, "a sandboxed build must be run with a trial sandbox"
        return self._agent.run(task, workdir, trace_dir, endpoint=endpoint)


class SandboxedScriptedAdapter(ScriptedAdapter):
    name = "sandbox_fixtures:SandboxedScriptedAdapter"
    supports_sandbox = True

    def build(self, candidate, model, settings: Mapping[str, Any], sandbox=None):
        agent = super().build(candidate, model, settings)
        return agent if sandbox is None else _SandboxedScriptedAgent(agent)
