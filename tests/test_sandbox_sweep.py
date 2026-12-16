"""The start-of-run sweep of networks and containers left behind by dead runs.

None of these need Docker: a fake `docker` executable on PATH answers from a JSON state file and
removes from it, so the backend's real argv is exercised and no real resource is ever touched.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from hive.sandbox import docker, open_backend

FAKE_DOCKER = r'''
import json, sys
from pathlib import Path

state_path = Path(__file__).with_name("state.json")
state = json.loads(state_path.read_text())
args = sys.argv[1:]
with Path(__file__).with_name("calls.log").open("a") as log:
    log.write(json.dumps(args) + "\n")

def matches(labels, flt):
    key, _, value = flt.removeprefix("label=").partition("=")
    return key in labels and (not value or labels[key] == value)

def listed(kind):
    flt = args[args.index("--filter") + 1]
    print("\n".join(item["id"] for item in state[kind] if matches(item["labels"], flt)))

def remove(kind, ids):
    failed = False
    for ident in ids:
        if ident in state.get("fail_remove", []):
            print(f"Error response from daemon: cannot remove {ident}", file=sys.stderr)
            failed = True
        else:
            state[kind] = [item for item in state[kind] if item["id"] != ident]
    state_path.write_text(json.dumps(state))
    sys.exit(1 if failed else 0)

if args[0] == "version":
    print("29.0.0")
elif args[:2] == ["image", "inspect"]:
    print(json.dumps([{"Id": "sha256:fake", "Config": {"Labels": None}}]))
elif args[0] == "ps":
    listed("containers")
elif args[:2] == ["network", "ls"]:
    listed("networks")
elif args[:2] == ["container", "inspect"]:
    print(json.dumps([{"Id": c["id"], "Created": c["created"], "State": {"Running": c["running"]},
                       "Config": {"Labels": c["labels"]}} for c in state["containers"] if c["id"] in args[2:]]))
elif args[:2] == ["network", "inspect"]:
    print(json.dumps([{"Id": n["id"], "Created": n["created"], "Labels": n["labels"]}
                      for n in state["networks"] if n["id"] in args[2:]]))
elif args[:2] == ["rm", "--force"]:
    remove("containers", args[2:])
elif args[:2] == ["network", "rm"]:
    remove("networks", args[2:])
else:
    print(f"fake docker: unsupported {args}", file=sys.stderr)
    sys.exit(2)
'''


class FakeDocker:
    def __init__(self, directory: Path):
        self.directory = directory
        self.state_path = directory / "state.json"
        self.calls_path = directory / "calls.log"
        # A shell launcher, not `#!{sys.executable}`: a shebang can't hold a path with a space,
        # and the interpreter's path has one when the checkout does (e.g. "CS 4701").
        program = directory / "fake_docker.py"
        program.write_text(FAKE_DOCKER)
        script = directory / "docker"
        script.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(program))} "$@"\n')
        script.chmod(0o755)
        self.state = {"containers": [], "networks": [], "fail_remove": []}
        self.save()

    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.state))

    def add(self, run: str, owner: dict[str, str] | None, *, running: bool = False, age_s: float = 0.0) -> None:
        """One network and one container for `run`, labelled the way the backend labels them."""
        labels = {docker.LABEL_RUN: run, docker.LABEL_TRIAL: "t1", **(owner or {})}
        created = (datetime.now(UTC) - timedelta(seconds=age_s)).strftime("%Y-%m-%dT%H:%M:%S.%f123Z")
        self.state["networks"].append({"id": f"net-{run}", "labels": labels, "created": created})
        self.state["containers"].append({"id": f"ctr-{run}", "labels": labels, "created": created, "running": running})
        self.save()

    def ids(self) -> set[str]:
        state = json.loads(self.state_path.read_text())
        return {item["id"] for item in state["containers"] + state["networks"]}

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.calls_path.read_text().splitlines()] if self.calls_path.exists() else []


@pytest.fixture
def fake_docker(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return FakeDocker(bin_dir)


def dead_pid() -> int:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def owner(pid: int, *, host: str | None = None, started: float | None = None) -> dict[str, str]:
    return {docker.LABEL_OWNER_HOST: host or socket.gethostname(), docker.LABEL_OWNER_PID: str(pid),
            docker.LABEL_OWNER_STARTED: f"{time.time() if started is None else started:.3f}"}  # fmt: skip


def sweep(caplog) -> docker.DockerBackend:
    backend = docker.DockerBackend(gateway_port=None, run_label="current")
    with caplog.at_level(logging.INFO, logger="hive"):
        backend.sweep_dead_runs()
    return backend


def test_every_resource_records_its_owning_process():
    backend = docker.DockerBackend(gateway_port=None, run_label="r")
    labels = backend.labels("t")
    assert labels[docker.LABEL_OWNER_HOST] == socket.gethostname()
    assert labels[docker.LABEL_OWNER_PID] == str(os.getpid())
    assert float(labels[docker.LABEL_OWNER_STARTED]) == pytest.approx(backend.started, abs=0.001)


def test_a_dead_runs_network_and_container_are_removed_and_logged(fake_docker, caplog):
    fake_docker.add("deadrun", owner(dead_pid()))
    sweep(caplog)
    assert fake_docker.ids() == set()
    assert "deadrun" in caplog.text


def test_a_live_runs_resources_are_kept(fake_docker, caplog):
    fake_docker.add("liverun", owner(os.getpid()))
    sweep(caplog)
    assert fake_docker.ids() == {"net-liverun", "ctr-liverun"}


def test_a_reused_pid_does_not_keep_a_dead_run(fake_docker, caplog):
    # The owner recorded a start long before this (live) process began: the pid was reused.
    fake_docker.add("reused", owner(os.getpid(), started=1_000_000_000.0))
    sweep(caplog)
    assert fake_docker.ids() == set()


def test_a_run_from_another_host_is_kept(fake_docker, caplog):
    fake_docker.add("elsewhere", owner(dead_pid(), host="some-other-machine.invalid"))
    sweep(caplog)
    assert fake_docker.ids() == {"net-elsewhere", "ctr-elsewhere"}


def test_the_backends_own_run_is_never_swept(fake_docker, caplog):
    fake_docker.add("current", owner(dead_pid()))
    sweep(caplog)
    assert fake_docker.ids() == {"net-current", "ctr-current"}


def test_an_unowned_leftover_is_removed_only_when_old_and_nothing_runs(fake_docker, caplog):
    old = docker.SWEEP_UNOWNED_MIN_AGE_S + 60
    fake_docker.add("old-stopped", None, age_s=old)
    fake_docker.add("old-running", None, running=True, age_s=old)
    fake_docker.add("recent", None, age_s=60)
    sweep(caplog)
    assert fake_docker.ids() == {"net-old-running", "ctr-old-running", "net-recent", "ctr-recent"}


def test_a_failed_removal_is_logged_and_the_sweep_goes_on(fake_docker, caplog):
    fake_docker.add("stuck", owner(dead_pid()))
    fake_docker.add("deadrun", owner(dead_pid()))
    fake_docker.state["fail_remove"] = ["ctr-stuck"]
    fake_docker.save()
    sweep(caplog)
    assert fake_docker.ids() == {"ctr-stuck"}
    assert "ctr-stuck" in caplog.text


def test_a_failed_removal_does_not_stop_the_backend_from_starting(fake_docker, caplog):
    fake_docker.add("stuck", owner(dead_pid()))
    fake_docker.state["fail_remove"] = ["ctr-stuck", "net-stuck"]
    fake_docker.save()
    with open_backend("docker", None, run_label="current") as backend:
        assert backend is not None
    assert ["rm", "--force", "ctr-stuck"] in fake_docker.calls()


def test_open_backend_sweeps_before_the_run_starts(fake_docker):
    fake_docker.add("deadrun", owner(dead_pid()))
    with open_backend("docker", None, run_label="current"):
        assert fake_docker.ids() == set()
