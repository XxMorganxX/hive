"""Where trials execute: on the host, or in containers whose only way out is the model gateway.

`[execution] backend` in the experiment config picks one, and `open_backend` is the one place
that reads it (P5):

- `"host"` (the default) yields None. Nothing changes: every adapter runs its trials as host
  processes exactly as before, and the run is labelled unisolated in run_meta.json and
  summary.json, with a warning when an agent that could run in a container doesn't.
- `"docker"` yields a running `DockerBackend` (hive/sandbox/docker.py): per-trial internal
  networks, an egress sidecar that relays only to the gateway and logs denied requests, and
  `--network none` verifiers. The images it runs are listed in hive/sandbox/images.py.

The controller passes the backend to `evaluate(..., sandbox=...)`. An adapter that can run in a
container says so with `supports_sandbox = True` and accepts `build(..., sandbox=backend)` and
`run(..., sandbox=trial)`; a suite that executes agent-written code accepts
`use_sandbox(backend)`. Nothing here knows any framework or suite.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from hive.config import DEFAULT_EXECUTION_BACKEND, EXECUTION_BACKENDS
from hive.sandbox.docker import (
    EGRESS_IMAGE,
    ContainerRun,
    DockerBackend,
    DockerTrial,
    EgressRecord,
    Mount,
    SandboxError,
)

if TYPE_CHECKING:
    from hive.gateway import ModelGateway

__all__ = [
    "BACKENDS",
    "DEFAULT_BACKEND",
    "ContainerRun",
    "DockerBackend",
    "DockerTrial",
    "EgressRecord",
    "Mount",
    "SandboxError",
    "execution_record",
    "open_backend",
    "unisolated_warning",
]

HOST = "host"
DOCKER = "docker"
BACKENDS = EXECUTION_BACKENDS  # parsed and checked by hive.config
DEFAULT_BACKEND = DEFAULT_EXECUTION_BACKEND


@contextmanager
def open_backend(kind: str, gateway: ModelGateway | None, *, run_label: str | None = None) -> Iterator[DockerBackend | None]:
    """The run's execution backend, for its duration: None for the host, a DockerBackend for docker.

    Raises SandboxError before anything runs when Docker is unavailable or the egress image
    is missing, and removes every container and network the run made when it ends. On the way
    in it sweeps what dead runs left behind (DockerBackend.sweep_dead_runs).
    """
    if kind == HOST:
        yield None
        return
    if kind != DOCKER:
        raise SandboxError(f"unknown execution backend {kind!r}; known: {', '.join(BACKENDS)}")
    port = urlsplit(gateway.base_url).port if gateway is not None else None
    with DockerBackend(gateway_port=port, run_label=run_label) as backend:
        backend.check_available()
        backend.sweep_dead_runs()
        backend.check_image(EGRESS_IMAGE)
        yield backend


def execution_record(kind: str, backend: DockerBackend | None) -> dict[str, Any]:
    """What run_meta.json records about where trials ran. An unisolated run says so."""
    if backend is not None:
        return backend.record()
    return {"backend": kind, "isolated": False}


def unisolated_warning(adapter: object) -> str | None:
    """The warning for an agent that could run in a container but runs on the host; None if none."""
    if not getattr(adapter, "supports_sandbox", False):
        return None
    name = getattr(adapter, "name", "?")
    return (f"agent {name!r} runs on the host with [execution] backend = \"host\": it can read the repository "
            "(including hidden tests) and reach the network. Don't trust these numbers; set backend = \"docker\" "
            "to isolate trials.")  # fmt: skip
