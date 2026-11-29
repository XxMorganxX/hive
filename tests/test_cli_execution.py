"""The CLI reports where trials ran, and Docker problems are one-line user errors."""

from __future__ import annotations

import json
from contextlib import contextmanager

import hive.cli
from hive.cli import main
from hive.sandbox import SandboxError
from test_cli import DRYRUN_EXACT, one_error_line


def test_run_prints_that_a_host_run_is_unisolated(tmp_path, capsys):
    assert main(["run", str(DRYRUN_EXACT), "--output-dir", str(tmp_path), "--run-id", "t"]) == 0
    assert "execution: host (unisolated)" in capsys.readouterr().out


def test_eval_records_the_backend_next_to_the_report(tmp_path, capsys):
    assert main(["eval", str(DRYRUN_EXACT), "--output-dir", str(tmp_path)]) == 0
    assert "execution: host (unisolated)" in capsys.readouterr().out
    (eval_dir,) = (tmp_path / "dryrun-exact-answer").iterdir()
    assert json.loads((eval_dir / "execution.json").read_text()) == {"backend": "host", "isolated": False}


def test_docker_being_unavailable_is_a_one_line_user_error(tmp_path, capsys, monkeypatch):
    @contextmanager
    def broken(kind, gateway, **kwargs):
        raise SandboxError("docker version failed: Cannot connect to the Docker daemon")
        yield

    monkeypatch.setattr(hive.cli, "open_backend", broken)
    assert main(["eval", str(DRYRUN_EXACT), "--output-dir", str(tmp_path)]) == 2
    assert "Docker daemon" in one_error_line(capsys.readouterr().err)
