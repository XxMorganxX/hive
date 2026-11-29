"""The Docker execution backend: one container per trial, whose only network path is the gateway.

This is trusted controller code, stdlib only, and it knows nothing about any framework. An
adapter describes what to run as a `ContainerRun` (image, argv, cwd, env, stdin, mounts,
timeout); this module runs it and returns the same `ProcessOutcome` the host path returns.

**Per run**, `DockerBackend` checks images (`check_image`: present, and built from the repo's
current inputs) and records their ids for run_meta.json. Every container and network it makes
carries the label `hive.sandbox.run=<run label>`, and `close()` removes whatever is left.

**Per trial**, `open_trial(endpoint)` returns a `DockerTrial`:

1. `docker network create --internal hive-<trial>`. An internal network has no route out, and
   Docker's embedded DNS on it resolves only names on that network (checked on Docker Desktop
   29.7.2: external names fail, `connect(1.1.1.1)` is "Network is unreachable").
2. The egress sidecar (hive/sandbox/egress.py, in the pinned Python base image), started on the
   default bridge and then connected to the trial network as `hive-egress`. It relays one port
   to the controller's gateway at host.docker.internal (on Docker Desktop that reaches the
   gateway's 127.0.0.1 bind, so the gateway is never exposed beyond loopback) and answers every
   proxied request with 403, printing its target.
3. `trial.endpoint` is the gateway endpoint with its base URL rewritten to the relay; the token
   is unchanged, so the gateway still authenticates and bills this trial alone. The provider
   key never leaves the controller: the sidecar is given only the gateway's port.
4. `trial.run(ContainerRun)` runs the agent's container on the trial network only, with the
   proxy variables set, and on a timeout stops the container itself (`docker kill`, TERM then
   KILL), so nothing it started survives: every process of a container dies with it.
5. `trial.close()` removes the agent containers, reads the sidecar's log into an
   `EgressRecord`, and removes the sidecar and the network. It never raises for cleanup.

**Mounts** appear inside the container at their host path, so argv, run specs and traces read
the same as on the host. The backend refuses mounts that would expose what isolation is for:
`/`, the user's home or the repository (or any directory containing them), any directory of the
`hive` package, and, except for verifiers, any file of the suites' task data.

**What the container can still learn:** the absolute paths of its own mounts (the run
directory's name and location), not anything around them. **What denied-egress detection
misses:** a client that ignores the proxy variables, or a raw socket. Those are blocked by the
network but leave no line.

`run_isolated` runs a verifier with `--network none` and no egress sidecar at all (P7: graders
see the agent's output, the agent never sees the grader).
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from hive.agents.process import ProcessOutcome
from hive.contracts import ModelEndpoint
from hive.sandbox.images import (
    LABEL_FRAMEWORK_VERSION,
    LABEL_SOURCE_SHA256,
    PYTHON_IMAGE,
    REPO_ROOT,
    ImageSpec,
)

DOCKER_BIN = "docker"

# The trial network's one reachable name, and its two ports (hive/sandbox/egress.py).
EGRESS_ALIAS = "hive-egress"
RELAY_PORT = 8080
PROXY_PORT = 3128
# How the sidecar, on the default bridge, reaches the controller's loopback-bound gateway.
HOST_FROM_CONTAINERS = "host.docker.internal"
EGRESS_SCRIPT = Path(__file__).resolve().with_name("egress.py")
EGRESS_SCRIPT_IN_CONTAINER = "/hive/egress.py"
EGRESS_IMAGE = PYTHON_IMAGE

LABEL_RUN = "hive.sandbox.run"
LABEL_TRIAL = "hive.sandbox.trial"
NAME_PREFIX = "hive"

# Added to every container's timeout, so a slow container start isn't charged to the agent or
# the solution under test.
CONTAINER_START_ALLOWANCE_S = 10.0
DOCKER_COMMAND_TIMEOUT_S = 60.0
SIDECAR_READY_TIMEOUT_S = 30.0
SIDECAR_POLL_S = 0.1
# After `docker kill`, how long the attached `docker run` gets to exit.
KILL_WAIT_S = 15.0

NOBODY = "65534:65534"
# HOME inside a container when the adapter sets none: the tmpfs, never the user's home.
CONTAINER_HOME = "/tmp"
# Never passed into a container: the image's PATH is the container's; a host PATH names host dirs.
UNPASSED_ENV = ("PATH",)
# Denied attempts kept per trial; the count is always complete.
MAX_RECORDED_DENIALS = 200


@dataclass(frozen=True)
class ResourceLimits:
    memory: str
    pids: int
    tmpfs_size: str


AGENT_LIMITS = ResourceLimits(memory="4g", pids=1024, tmpfs_size="1g")
VERIFIER_LIMITS = ResourceLimits(memory="1g", pids=256, tmpfs_size="256m")
SIDECAR_LIMITS = ResourceLimits(memory="128m", pids=64, tmpfs_size="16m")


class SandboxError(RuntimeError):
    """The sandbox could not be set up or a run was refused. Never a trial outcome (P8)."""


@dataclass(frozen=True)
class Mount:
    """A host path made visible inside the container at the same absolute path."""

    path: Path
    writable: bool = False


@dataclass(frozen=True)
class ContainerRun:
    """One process to run in a container: what an adapter (or a suite's verifier) asks for."""

    image: ImageSpec
    argv: tuple[str, ...]
    cwd: Path
    mounts: tuple[Mount, ...]
    stdout_path: Path  # on the host: the container's stdout, as written
    stderr_path: Path
    timeout_s: float
    env: Mapping[str, str] = field(default_factory=dict)
    stdin_text: str | None = None
    term_grace_s: float = 5.0


@dataclass(frozen=True)
class ImageInfo:
    tag: str
    id: str
    framework_version: str | None


@dataclass(frozen=True)
class EgressAttempt:
    method: str
    target: str


@dataclass(frozen=True)
class EgressRecord:
    """What the egress sidecar saw of one trial: every proxied attempt was denied."""

    total: int  # every denied attempt, including those past MAX_RECORDED_DENIALS
    attempts: tuple[EgressAttempt, ...]  # the first MAX_RECORDED_DENIALS, in order
    relay_errors: tuple[str, ...] = ()  # the gateway could not be reached through the relay
    ready: bool = True  # the sidecar reported it was listening

    @property
    def targets(self) -> tuple[str, ...]:
        return tuple(sorted({attempt.target for attempt in self.attempts}))

    def to_dict(self) -> dict[str, Any]:
        return {"total": self.total, "attempts": [{"method": a.method, "target": a.target} for a in self.attempts],
                "relay_errors": list(self.relay_errors), "ready": self.ready}  # fmt: skip

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EgressRecord:
        return cls(total=data["total"], attempts=tuple(EgressAttempt(**a) for a in data["attempts"]),
                   relay_errors=tuple(data["relay_errors"]), ready=data["ready"])  # fmt: skip


# --- pure parts: argv, mounts, environment, log parsing -----------------------------------------


def container_user() -> str:
    """The host user's uid:gid, so files written into mounts belong to the user; never root."""
    uid, gid = os.getuid(), os.getgid()
    return NOBODY if uid == 0 else f"{uid}:{gid}"


def proxy_environment() -> dict[str, str]:
    """Every proxy variable common clients read, pointed at the deny-and-log proxy. The relay is
    exempt, so model calls go straight to the gateway."""
    proxy = f"http://{EGRESS_ALIAS}:{PROXY_PORT}"
    env = {name: proxy for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")}
    env.update({"NO_PROXY": EGRESS_ALIAS, "no_proxy": EGRESS_ALIAS, "NODE_USE_ENV_PROXY": "1"})
    return env


def container_endpoint(endpoint: ModelEndpoint) -> ModelEndpoint:
    """The gateway endpoint as a trial container reaches it: through the relay, same token."""
    path = urlsplit(endpoint.base_url).path or "/v1"
    return ModelEndpoint(base_url=f"http://{EGRESS_ALIAS}:{RELAY_PORT}{path}", api_key=endpoint.api_key)


def forbidden_mount_problem(path: Path, *, allow_suite_data: bool = False) -> str | None:
    """Why `path` must not be mounted, or None. A floor under every adapter's own choice of mounts."""
    resolved = path.resolve()
    for protected, what in ((REPO_ROOT, "the repository"), (Path.home().resolve(), "the user's home")):
        if protected == resolved or protected.is_relative_to(resolved):
            return f"{resolved} is or contains {what}, which is never mounted into a container"
    package = REPO_ROOT / "hive"
    if resolved.is_relative_to(package):
        if resolved.is_dir():
            return f"{resolved} is a directory of the hive package, which is never mounted; mount single files"
        if not allow_suite_data and resolved.is_relative_to(package / "suites"):
            return f"{resolved} is suite data, which is never mounted into an agent container"
    return None


def mount_args(mounts: Sequence[Mount], *, allow_suite_data: bool = False) -> list[str]:
    args: list[str] = []
    for mount in mounts:
        if not mount.path.is_absolute():
            raise SandboxError(f"mount {mount.path} is not an absolute path")
        if not mount.path.exists():
            raise SandboxError(f"mount {mount.path} does not exist")
        resolved = mount.path.resolve()
        if any(character in str(resolved) for character in ',"\n'):
            raise SandboxError(f"mount {resolved} has a comma, quote or newline, which --mount can't express")
        problem = forbidden_mount_problem(resolved, allow_suite_data=allow_suite_data)
        if problem is not None:
            raise SandboxError(problem)
        spec = f"type=bind,source={resolved},target={resolved}"
        args += ["--mount", spec if mount.writable else f"{spec},readonly"]
    return args


def _env_args(env: Mapping[str, str]) -> list[str]:
    args: list[str] = []
    for name in sorted(env):
        if not name or "=" in name or "\0" in name or "\0" in env[name]:
            raise SandboxError(f"environment variable {name!r} can't be passed to a container")
        args += ["--env", f"{name}={env[name]}"]
    return args


def _label_args(labels: Mapping[str, str]) -> list[str]:
    return [arg for name in sorted(labels) for arg in ("--label", f"{name}={labels[name]}")]


def _hardening_args(user: str, limits: ResourceLimits) -> list[str]:
    return [
        "--user", user,
        "--init",  # PID 1 forwards signals and reaps; the container dies with it
        "--read-only",
        "--tmpfs", f"/tmp:rw,exec,nosuid,size={limits.tmpfs_size}",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--pids-limit", str(limits.pids),
        "--memory", limits.memory,
    ]  # fmt: skip


def run_argv(run: ContainerRun, *, name: str, network: str, user: str, labels: Mapping[str, str],
             limits: ResourceLimits, extra_env: Mapping[str, str], allow_suite_data: bool = False,
             docker_bin: str = DOCKER_BIN) -> list[str]:  # fmt: skip
    """`docker run` for one ContainerRun, attached (no -d) so stdout and stderr stream back."""
    env = {key: value for key, value in run.env.items() if key not in UNPASSED_ENV}
    env.setdefault("HOME", CONTAINER_HOME)
    env.update(extra_env)
    return [
        docker_bin, "run", "--name", name,
        *_label_args(labels),
        "--network", network,
        *_hardening_args(user, limits),
        *(["--interactive"] if run.stdin_text is not None else []),
        "--workdir", str(run.cwd.resolve()),
        *mount_args(run.mounts, allow_suite_data=allow_suite_data),
        *_env_args(env),
        run.image.tag,
        *run.argv,
    ]  # fmt: skip


def sidecar_argv(*, name: str, labels: Mapping[str, str], gateway_port: int | None,
                 docker_bin: str = DOCKER_BIN) -> list[str]:  # fmt: skip
    """`docker run -d` for a trial's egress sidecar. It is trusted code, given only the gateway's port."""
    relay = ["--relay-port", str(RELAY_PORT), "--gateway", f"{HOST_FROM_CONTAINERS}:{gateway_port}"]
    return [
        docker_bin, "run", "--detach", "--name", name,
        *_label_args(labels),
        "--network", "bridge",
        *_hardening_args(NOBODY, SIDECAR_LIMITS),
        "--mount", f"type=bind,source={EGRESS_SCRIPT},target={EGRESS_SCRIPT_IN_CONTAINER},readonly",
        EGRESS_IMAGE.tag,
        "python", "-I", "-u", EGRESS_SCRIPT_IN_CONTAINER, "--proxy-port", str(PROXY_PORT),
        *(relay if gateway_port is not None else []),
    ]  # fmt: skip


def parse_egress_log(text: str) -> EgressRecord:
    """The sidecar's stdout as an EgressRecord. Lines that aren't its JSON events are ignored."""
    attempts: list[EgressAttempt] = []
    relay_errors: list[str] = []
    total = 0
    ready = False
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("event")
        if kind == "ready":
            ready = True
        elif kind == "denied":
            total += 1
            if len(attempts) < MAX_RECORDED_DENIALS:
                attempts.append(EgressAttempt(method=str(event.get("method", "?")), target=str(event.get("target", ""))))
        elif kind == "relay_error":
            relay_errors.append(str(event.get("error", "")))
    return EgressRecord(total=total, attempts=tuple(attempts), relay_errors=tuple(relay_errors), ready=ready)


# --- running things ------------------------------------------------------------------------------


def _new_id() -> str:
    return secrets.token_hex(6)


class DockerBackend:
    """One run's Docker backend. Use as a context manager, or call close() when done."""

    kind = "docker"

    def __init__(self, *, gateway_port: int | None, run_label: str | None = None, docker_bin: str = DOCKER_BIN):
        self.gateway_port = gateway_port
        self.run_label = run_label or _new_id()
        self.docker_bin = docker_bin
        self.user = container_user()
        self._images: dict[str, ImageInfo] = {}
        self._server_version: str | None = None

    def __enter__(self) -> DockerBackend:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # --- docker CLI ---------------------------------------------------------------------------

    def _docker(self, *args: str, timeout_s: float = DOCKER_COMMAND_TIMEOUT_S,
                check: bool = True) -> subprocess.CompletedProcess[str]:  # fmt: skip
        try:
            completed = subprocess.run([self.docker_bin, *args], capture_output=True, text=True,
                                       stdin=subprocess.DEVNULL, timeout=timeout_s)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SandboxError(f"docker {args[0] if args else ''} failed: {error}") from error
        if check and completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip().splitlines()[-1:] or ["no output"]
            raise SandboxError(f"docker {' '.join(args[:2])} failed: {detail[0]}")
        return completed

    def _quiet(self, *args: str) -> None:
        """Cleanup: never raises, never waits long."""
        try:
            subprocess.run([self.docker_bin, *args], capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=DOCKER_COMMAND_TIMEOUT_S)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            pass

    def labels(self, trial: str | None = None) -> dict[str, str]:
        labels = {LABEL_RUN: self.run_label}
        if trial is not None:
            labels[LABEL_TRIAL] = trial
        return labels

    def check_available(self) -> str:
        """The Docker server version; SandboxError when Docker isn't running."""
        if self._server_version is None:
            completed = self._docker("version", "--format", "{{.Server.Version}}")
            self._server_version = completed.stdout.strip()
        return self._server_version

    # --- images -------------------------------------------------------------------------------

    def _inspect_image(self, tag: str) -> dict[str, Any] | None:
        completed = self._docker("image", "inspect", tag, check=False)
        if completed.returncode != 0:
            return None
        try:
            data = json.loads(completed.stdout)
        except ValueError:
            return None
        return data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else None

    def check_image(self, spec: ImageSpec) -> ImageInfo:
        """The image's id, after checking it exists and, for a built image, that it was built
        from the repo's current inputs at the spec's version. Recorded for run_meta.json."""
        data = self._inspect_image(spec.tag)
        if data is None:
            raise SandboxError(f"image {spec.tag} is not available; run scripts/build-images.sh {spec.name}")
        labels = (data.get("Config") or {}).get("Labels") or {}
        version = labels.get(LABEL_FRAMEWORK_VERSION)
        if spec.built:
            if labels.get(LABEL_SOURCE_SHA256) != spec.source_sha256():
                raise SandboxError(f"image {spec.tag} is stale: it was not built from the repo's current "
                                   f"{spec.dockerfile.parent.name}/ inputs; run scripts/build-images.sh {spec.name}")  # fmt: skip
            if version != spec.framework_version:
                raise SandboxError(f"image {spec.tag} provides version {version!r}, not {spec.framework_version!r}")
        info = ImageInfo(tag=spec.tag, id=str(data.get("Id", "")), framework_version=version)
        self._images[spec.tag] = info
        return info

    def image_output(self, spec: ImageSpec, argv: Sequence[str], timeout_s: float) -> subprocess.CompletedProcess[str]:
        """Run a short command in the image with no network and no mounts (a version check)."""
        name = f"{NAME_PREFIX}-{self.run_label}-check-{_new_id()}"
        command = [self.docker_bin, "run", "--rm", "--name", name, *_label_args(self.labels()), "--network", "none",
                   *_hardening_args(self.user, VERIFIER_LIMITS), spec.tag, *argv]  # fmt: skip
        try:
            return subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                  timeout=timeout_s + CONTAINER_START_ALLOWANCE_S)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as error:
            self._quiet("rm", "--force", name)
            raise SandboxError(f"could not run {list(argv)} in {spec.tag}: {error}") from error

    # --- trials and verifiers -----------------------------------------------------------------

    def open_trial(self, endpoint: ModelEndpoint | None) -> DockerTrial:
        """A fresh internal network and egress sidecar for one trial. Raises SandboxError if
        either can't be set up; whatever was made is removed first."""
        if endpoint is not None and self.gateway_port is None:
            raise SandboxError("a trial has a gateway endpoint but the backend was given no gateway port")
        trial = DockerTrial(self, _new_id(), endpoint)
        try:
            trial.start()
        except BaseException:
            trial.close()
            raise
        return trial

    def run_isolated(self, run: ContainerRun, *, allow_suite_data: bool = False) -> ProcessOutcome:
        """Run a verifier: no network at all, nothing mounted but what `run` names."""
        name = f"{NAME_PREFIX}-{self.run_label}-verify-{_new_id()}"
        argv = run_argv(run, name=name, network="none", user=self.user, labels=self.labels(), limits=VERIFIER_LIMITS,
                        extra_env={}, allow_suite_data=allow_suite_data, docker_bin=self.docker_bin)  # fmt: skip
        return self._run_attached(argv, name, run)

    def _run_attached(self, argv: list[str], name: str, run: ContainerRun) -> ProcessOutcome:
        """Run `docker run` attached; on timeout, kill the container itself. Always removes it."""
        stdin = subprocess.PIPE if run.stdin_text is not None else subprocess.DEVNULL
        with run.stdout_path.open("wb") as stdout_file, run.stderr_path.open("wb") as stderr_file:
            try:
                process = subprocess.Popen(argv, stdin=stdin, stdout=stdout_file, stderr=stderr_file)
            except OSError as error:
                return ProcessOutcome(b"", b"", None, False, error)
            timed_out = False
            try:
                if run.stdin_text is not None:
                    try:
                        process.stdin.write(run.stdin_text.encode())
                        process.stdin.close()
                    except BrokenPipeError:
                        pass
                process.wait(timeout=run.timeout_s + CONTAINER_START_ALLOWANCE_S)
            except subprocess.TimeoutExpired:
                timed_out = True
                self._stop_container(name, run.term_grace_s)
            finally:
                if process.poll() is None:  # e.g. Ctrl-C mid-run: the container must not outlive it
                    self._stop_container(name, 0.0)
                try:
                    process.wait(timeout=KILL_WAIT_S)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                self._quiet("rm", "--force", name)
        stdout, stderr = run.stdout_path.read_bytes(), run.stderr_path.read_bytes()
        if not timed_out and process.returncode == 125:
            # Docker's own failure (bad mount, missing image): the command never started.
            detail = stderr.decode(errors="replace").strip().splitlines()[-1:] or ["no output"]
            return ProcessOutcome(stdout, stderr, None, False, OSError(f"docker run failed: {detail[0]}"))
        return ProcessOutcome(stdout, stderr, None if timed_out else process.returncode, timed_out, None)

    def _stop_container(self, name: str, grace_s: float) -> None:
        if grace_s > 0:
            self._quiet("kill", "--signal", "TERM", name)
            deadline = time.monotonic() + grace_s
            while time.monotonic() < deadline and self._is_running(name):
                time.sleep(0.2)
        self._quiet("kill", name)

    def _is_running(self, name: str) -> bool:
        try:
            completed = subprocess.run([self.docker_bin, "inspect", "--format", "{{.State.Running}}", name],
                                       capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                       timeout=DOCKER_COMMAND_TIMEOUT_S)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return False
        return completed.stdout.strip() == "true"

    # --- the run's record ---------------------------------------------------------------------

    def record(self) -> dict[str, Any]:
        """What run_meta.json says about the backend: versions and image ids, never a token."""
        return {
            "backend": self.kind,
            "isolated": True,
            "docker_server_version": self._server_version,
            "images": {tag: info.id for tag, info in sorted(self._images.items())},
            "network": f"per-trial --internal network; egress sidecar '{EGRESS_ALIAS}' relays only to the "
                       f"model gateway and denies (and logs) every proxied request",
        }  # fmt: skip

    def close(self) -> None:
        """Remove every container and network this run left behind. Never raises."""
        label = f"label={LABEL_RUN}={self.run_label}"
        try:
            listed = subprocess.run([self.docker_bin, "ps", "--all", "--quiet", "--filter", label],
                                    capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                    timeout=DOCKER_COMMAND_TIMEOUT_S).stdout.split()  # fmt: skip
            if listed:
                self._quiet("rm", "--force", *listed)
            networks = subprocess.run([self.docker_bin, "network", "ls", "--quiet", "--filter", label],
                                      capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                      timeout=DOCKER_COMMAND_TIMEOUT_S).stdout.split()  # fmt: skip
            if networks:
                self._quiet("network", "rm", *networks)
        except (OSError, subprocess.TimeoutExpired):
            pass


class DockerTrial:
    """One trial's network, sidecar and agent containers. Opened by DockerBackend.open_trial."""

    def __init__(self, backend: DockerBackend, trial_id: str, endpoint: ModelEndpoint | None):
        self.backend = backend
        self.trial_id = trial_id
        self.prefix = f"{NAME_PREFIX}-{backend.run_label}-{trial_id}"
        self.network = self.prefix
        self.sidecar = f"{self.prefix}-egress"
        # What the agent must use: the relay, with the trial's own token.
        self.endpoint = container_endpoint(endpoint) if endpoint is not None else None
        self._runs = 0
        self._closed: EgressRecord | None = None

    def start(self) -> None:
        backend = self.backend
        labels = backend.labels(self.trial_id)
        backend._docker("network", "create", "--internal", *_label_args(labels), self.network)
        backend._docker(*sidecar_argv(name=self.sidecar, labels=labels, gateway_port=backend.gateway_port,
                                      docker_bin=backend.docker_bin)[1:])  # fmt: skip
        backend._docker("network", "connect", "--alias", EGRESS_ALIAS, self.network, self.sidecar)
        deadline = time.monotonic() + SIDECAR_READY_TIMEOUT_S
        while True:
            logs = backend._docker("logs", self.sidecar, check=False)
            if parse_egress_log(logs.stdout).ready:
                return
            if time.monotonic() > deadline:
                raise SandboxError(f"the egress sidecar did not become ready: {(logs.stderr or logs.stdout)[-300:]}")
            time.sleep(SIDECAR_POLL_S)

    def run(self, run: ContainerRun) -> ProcessOutcome:
        """Run one agent process on the trial network, with the proxy variables set."""
        if self._closed is not None:
            raise SandboxError("this trial's sandbox is already closed")
        self._runs += 1
        name = f"{self.prefix}-agent-{self._runs}"
        backend = self.backend
        try:
            argv = run_argv(run, name=name, network=self.network, user=backend.user, labels=backend.labels(self.trial_id),
                            limits=AGENT_LIMITS, extra_env=proxy_environment(), docker_bin=backend.docker_bin)  # fmt: skip
        except SandboxError as error:
            # The adapter asked for something the sandbox refuses: the run never starts.
            return ProcessOutcome(b"", b"", None, False, OSError(str(error)))
        return backend._run_attached(argv, name, run)

    def close(self) -> EgressRecord:
        """Remove everything the trial made and return what the sidecar denied. Never raises."""
        if self._closed is not None:
            return self._closed
        backend = self.backend
        for index in range(1, self._runs + 1):
            backend._quiet("rm", "--force", f"{self.prefix}-agent-{index}")
        try:
            logs = subprocess.run([backend.docker_bin, "logs", self.sidecar], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=DOCKER_COMMAND_TIMEOUT_S).stdout  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            logs = ""
        backend._quiet("rm", "--force", self.sidecar)
        backend._quiet("network", "rm", self.network)
        self._closed = parse_egress_log(logs)
        return self._closed
