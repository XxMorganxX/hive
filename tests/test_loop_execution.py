"""The loop's execution-backend wiring: one entry point, the recorded label, and the host warning."""

from __future__ import annotations

import json
import logging
import shutil
from contextlib import contextmanager

import pytest

import hive.loop
from sandbox_fixtures import FakeBackend
from test_loop import EXACT_SEED, make_config, run


def test_a_host_run_is_labelled_unisolated_in_run_meta_and_summary(tmp_path):
    summary = run(tmp_path)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["execution"] == {"backend": "host", "isolated": False}
    on_disk = json.loads((summary.run_dir / "summary.json").read_text())
    assert on_disk["execution"] == {"backend": "host", "isolated": False}


def test_a_scripted_agent_on_the_host_gets_no_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="hive"):
        run(tmp_path)
    assert not [record for record in caplog.records if "runs on the host" in record.getMessage()]


def sandboxed_seed(tmp_path):
    seed = tmp_path / "seed"
    shutil.copytree(EXACT_SEED, seed)
    manifest = seed / "candidate.toml"
    manifest.write_text(manifest.read_text().replace('agent = "scripted"',
                                                     'agent = "sandbox_fixtures:SandboxedScriptedAdapter"'))
    return seed


def test_an_isolatable_agent_on_the_host_is_warned_about(tmp_path, caplog):
    sandboxed_seed(tmp_path)
    with caplog.at_level(logging.WARNING, logger="hive"):
        run(tmp_path)
    assert [record for record in caplog.records if "runs on the host" in record.getMessage()]


def test_a_docker_run_uses_the_one_entry_point_and_records_the_backend(tmp_path, monkeypatch):
    sandboxed_seed(tmp_path)
    backend = FakeBackend()
    opened = []

    @contextmanager
    def fake_open_backend(kind, gateway, **kwargs):
        opened.append(kind)
        yield backend

    monkeypatch.setattr(hive.loop, "open_backend", fake_open_backend)
    summary = run(tmp_path, execution_backend="docker")
    assert opened == ["docker"]
    assert backend.trials and all(trial.closed for trial in backend.trials)
    meta = json.loads((summary.run_dir / "run_meta.json").read_text())
    assert meta["execution"]["backend"] == "docker"
    assert meta["execution"]["images"] == {"hive-test:1": "sha256:test"}
    assert meta["config"]["execution_backend"] == "docker"
    on_disk = json.loads((summary.run_dir / "summary.json").read_text())
    trials = len(backend.trials)
    assert on_disk["execution"] == {"backend": "docker", "isolated": True, "trials_with_denied_egress": trials,
                                    "egress_denied_attempts": trials}  # fmt: skip


def test_a_backend_that_cannot_start_leaves_no_run_dir(tmp_path, monkeypatch):
    from hive.sandbox import SandboxError

    @contextmanager
    def broken(kind, gateway, **kwargs):
        raise SandboxError("Docker is not running")
        yield

    sandboxed_seed(tmp_path)
    monkeypatch.setattr(hive.loop, "open_backend", broken)
    with pytest.raises(SandboxError):
        run(tmp_path, execution_backend="docker")
    assert not (tmp_path / "out" / "loop-test" / "r1").exists()


def test_docker_with_an_agent_that_cannot_be_isolated_fails_before_the_run_dir_exists(tmp_path):
    from hive.loop import LoopError

    with pytest.raises(LoopError, match="container"):
        run(tmp_path, execution_backend="docker")  # the scripted seed declares no supports_sandbox
    assert not (tmp_path / "out" / "loop-test" / "r1").exists()
