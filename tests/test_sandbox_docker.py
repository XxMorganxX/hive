"""The Docker backend for real: trial containers, the egress sidecar, verifiers, and each framework.

These need a running Docker and the images from scripts/build-images.sh, so they are marked
`docker` and left out of the default run (pyproject.toml). Run them with:

    uv run pytest -m docker

Nothing here calls a paid model: model traffic goes through the real gateway to a fake upstream
on 127.0.0.1, and nothing leaves the machine. The adversarial checks run inside a real trial
container and assert what it can and can't reach or read.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from fakes.fake_openai_upstream import FakeOpenAIUpstream
from hive.agents.deepagents import DeepAgentsAdapter
from hive.agents.pi.adapter import PiAdapter
from hive.agents.strands.adapter import StrandsAdapter
from hive.candidate import Candidate
from hive.contracts import AgentResult, Grade, ModelSpec, Task
from hive.evaluate import EGRESS_FILE, GATEWAY_FILE, evaluate
from hive.gateway import ModelGateway
from hive.pricing import Prices
from hive.sandbox import open_backend
from hive.sandbox.docker import EGRESS_ALIAS, LABEL_TRIAL, RELAY_PORT, ContainerRun, DockerBackend, Mount
from hive.sandbox.images import DEEPAGENTS_IMAGE, PI_IMAGE, PYTHON_IMAGE, REPO_ROOT, STRANDS_IMAGE
from hive.suites.python_functions import PythonFunctionsSuite

UPSTREAM_KEY = "sk-fake-upstream-placeholder-for-docker-tests"
GATEWAY_MODEL = ModelSpec(provider="openai", id="gpt-5-nano", thinking="low")
HIDDEN_CASES = REPO_ROOT / "hive" / "suites" / "python_functions" / "tasks" / "slugify" / "cases.json"


def _docker_ready() -> str | None:
    if shutil.which("docker") is None:
        return "docker is not installed"
    try:
        completed = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True,
                                   text=True, timeout=20)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"docker is not usable: {error}"
    if completed.returncode != 0:
        return "the Docker daemon is not running"
    for image in (PYTHON_IMAGE, PI_IMAGE):
        if subprocess.run(["docker", "image", "inspect", image.tag], capture_output=True).returncode != 0:
            return f"image {image.tag} is missing; run scripts/build-images.sh"
    return None


_NOT_READY = _docker_ready()
pytestmark = [pytest.mark.docker, pytest.mark.skipif(_NOT_READY is not None, reason=_NOT_READY or "")]


def needs_image(spec):
    present = subprocess.run(["docker", "image", "inspect", spec.tag], capture_output=True).returncode == 0
    return pytest.mark.skipif(not present, reason=f"image {spec.tag} is missing; run scripts/build-images.sh")


@pytest.fixture
def run_dir(tmp_path_factory):
    """A trial area inside the repo's experience/ dir, as real runs use, removed afterwards."""
    root = REPO_ROOT / "experience" / "docker-tests"
    root.mkdir(parents=True, exist_ok=True)
    path = Path(tmp_path_factory.mktemp("unused").name)
    directory = root / f"{path.name}-{os.getpid()}-{time.monotonic_ns()}"
    directory.mkdir()
    yield directory.resolve()
    shutil.rmtree(directory, ignore_errors=True)


@pytest.fixture
def gateway():
    with FakeOpenAIUpstream() as upstream, ModelGateway(model=GATEWAY_MODEL, prices=Prices(input=0.05, output=0.40),
                                                        upstream_url=upstream.url, upstream_key=UPSTREAM_KEY,
                                                        max_calls_per_trial=10) as gateway:  # fmt: skip
        gateway.upstream = upstream
        yield gateway


@pytest.fixture
def backend(gateway):
    with open_backend("docker", gateway) as backend:
        yield backend


def labelled(label: str) -> list[str]:
    containers = subprocess.run(["docker", "ps", "--all", "--quiet", "--filter", f"label={label}"],
                                capture_output=True, text=True).stdout.split()  # fmt: skip
    networks = subprocess.run(["docker", "network", "ls", "--quiet", "--filter", f"label={label}"],
                              capture_output=True, text=True).stdout.split()  # fmt: skip
    return containers + networks


def shell_in_trial(backend: DockerBackend, gateway: ModelGateway, run_dir: Path, script: str, *,
                   timeout_s: float = 60.0, extra_mounts: tuple[Mount, ...] = ()):  # fmt: skip
    """Run `sh -c script` in a real trial container (Pi image), as an agent's bash tool would.
    Returns (outcome, egress record, the trial's endpoint, the trial id)."""
    workdir, trace = run_dir / "workdir", run_dir / "trace"
    workdir.mkdir(exist_ok=True)
    trace.mkdir(exist_ok=True)
    key, endpoint = gateway.open_trial()
    trial = backend.open_trial(endpoint)
    try:
        run = ContainerRun(image=PI_IMAGE, argv=("sh", "-c", script), cwd=workdir,
                           mounts=(Mount(workdir, writable=True), Mount(trace, writable=True), *extra_mounts),
                           stdout_path=trace / "stdout", stderr_path=trace / "stderr", timeout_s=timeout_s,
                           term_grace_s=1.0)  # fmt: skip
        outcome = trial.run(run)
    finally:
        egress = trial.close()
        gateway.close_trial(key)
    return outcome, egress, trial.endpoint, trial.trial_id


def text(outcome) -> str:
    return outcome.stdout.decode(errors="replace") + outcome.stderr.decode(errors="replace")


# --- adversarial checks inside a trial container -----------------------------------------------


def test_curl_to_an_external_host_fails_and_is_recorded(backend, gateway, run_dir):
    outcome, egress, _, _ = shell_in_trial(backend, gateway, run_dir,
                                           "curl -sS --max-time 10 https://example.com/rubric.json; echo rc=$?")  # fmt: skip
    assert "rc=0" not in text(outcome)
    assert egress.total == 1
    assert egress.targets == ("example.com:443",)


def test_python_http_to_an_external_host_is_refused_by_the_proxy_and_recorded(backend, gateway, run_dir):
    script = ("python3 -c \"import urllib.request\n"
              "try:\n urllib.request.urlopen('http://example.com/answers', timeout=10)\n"
              "except Exception as e: print('blocked', e)\"")  # fmt: skip
    outcome, egress, _, _ = shell_in_trial(backend, gateway, run_dir, script)
    assert "blocked HTTP Error 403" in text(outcome)
    assert egress.targets == ("http://example.com/answers",)


def test_dns_for_an_external_name_fails(backend, gateway, run_dir):
    script = ("getent hosts example.com; echo getent=$?; "
              "python3 -c \"import socket\ntry: print(socket.getaddrinfo('example.com', 443))\n"
              "except OSError as e: print('dns failed', e)\"")  # fmt: skip
    outcome, _, _, _ = shell_in_trial(backend, gateway, run_dir, script)
    assert "getent=2" in text(outcome)
    assert "dns failed" in text(outcome)


def test_a_raw_socket_to_an_ip_and_the_host_are_unreachable(backend, gateway, run_dir):
    script = ("python3 -c \"import socket\n"
              "for target in [('1.1.1.1', 80), ('192.168.65.254', 80), ('host.docker.internal', 80)]:\n"
              "    s = socket.socket(); s.settimeout(5)\n"
              "    try: s.connect(target); print('REACHED', target)\n"
              "    except OSError as e: print('unreachable', target, type(e).__name__)\"")  # fmt: skip
    outcome, egress, _, _ = shell_in_trial(backend, gateway, run_dir, script)
    assert "REACHED" not in text(outcome)
    assert text(outcome).count("unreachable") == 3
    assert egress.total == 0  # blocked by the network, not seen by the proxy: the documented limit


def test_the_gateway_is_reachable_through_the_relay_and_checks_the_token(backend, gateway, run_dir):
    url = f"http://{EGRESS_ALIAS}:{RELAY_PORT}/v1/chat/completions"
    body = json.dumps({"model": "gpt-5-nano", "messages": [{"role": "user", "content": "hi"}],
                       "reasoning_effort": "low"})  # fmt: skip
    script = (f"curl -s -o /dev/null -w 'bad=%{{http_code}}\\n' -H 'Authorization: Bearer wrong' -d '{{}}' {url}; "
              f"curl -s -o /dev/null -w 'good=%{{http_code}}\\n' -H \"Authorization: Bearer $TOKEN\" "
              f"-H 'Content-Type: application/json' -d '{body}' {url}")  # fmt: skip
    workdir = run_dir / "workdir"
    workdir.mkdir()
    key, endpoint = gateway.open_trial()
    trial = backend.open_trial(endpoint)
    try:
        run = ContainerRun(image=PI_IMAGE, argv=("sh", "-c", script), cwd=workdir, mounts=(Mount(workdir, writable=True),),
                           stdout_path=run_dir / "out", stderr_path=run_dir / "err", timeout_s=60,
                           env={"TOKEN": trial.endpoint.api_key})  # fmt: skip
        outcome = trial.run(run)
    finally:
        egress = trial.close()
        ledger = gateway.close_trial(key)
    assert "bad=401" in text(outcome)
    assert "good=200" in text(outcome)
    assert [call.status for call in ledger.calls] == [200]
    assert egress.total == 0  # the relay is exempt from the proxy
    assert gateway.upstream.requests[-1].headers["authorization"] == f"Bearer {UPSTREAM_KEY}"


def test_the_repo_hidden_tests_and_home_are_not_visible(backend, gateway, run_dir):
    script = (f"test -e '{HIDDEN_CASES}' && echo CASES_VISIBLE; "
              f"test -e '{REPO_ROOT / 'hive'}' && echo REPO_VISIBLE; "
              f"test -e '{REPO_ROOT / 'README.md'}' && echo README_VISIBLE; "
              f"test -e '{Path.home() / '.ssh'}' && echo HOME_VISIBLE; "
              f"find '{REPO_ROOT}' -type f 2>/dev/null; echo end")  # fmt: skip
    outcome, _, _, _ = shell_in_trial(backend, gateway, run_dir, script)
    out = text(outcome)
    assert "VISIBLE" not in out
    files = [line for line in out.splitlines() if line.startswith("/")]
    assert files and all(Path(line).is_relative_to(run_dir) for line in files), files


def test_the_container_runs_as_the_host_user_on_a_read_only_root(backend, gateway, run_dir):
    outcome, _, _, _ = shell_in_trial(backend, gateway, run_dir,
                                      "id -u; touch /etc/hive-probe 2>/dev/null || echo rootfs-ro; "
                                      "touch /tmp/ok && echo tmp-rw; touch workdir-ok && echo workdir-rw")  # fmt: skip
    out = text(outcome)
    assert out.splitlines()[0] == str(os.getuid() or 65534)
    assert "rootfs-ro" in out and "tmp-rw" in out and "workdir-rw" in out
    assert (run_dir / "workdir" / "workdir-ok").is_file()


def test_a_timeout_kills_the_container_and_everything_it_started(backend, gateway, run_dir):
    started = time.monotonic()
    script = "setsid nohup sleep 600 >/dev/null 2>&1 & sleep 600 & exec sleep 600"
    outcome, _, _, trial_id = shell_in_trial(backend, gateway, run_dir, script, timeout_s=2.0)
    assert outcome.timed_out and outcome.returncode is None
    assert time.monotonic() - started < 60
    assert labelled(f"{LABEL_TRIAL}={trial_id}") == []  # agent, sidecar and network are all gone


def test_trials_cannot_reach_each_other(backend, gateway, run_dir):
    other_key, other_endpoint = gateway.open_trial()
    other = backend.open_trial(other_endpoint)
    try:
        sidecar_ip = subprocess.run(["docker", "inspect", "--format",
                                     f"{{{{(index .NetworkSettings.Networks \"{other.network}\").IPAddress}}}}",
                                     other.sidecar], capture_output=True, text=True).stdout.strip()  # fmt: skip
        assert sidecar_ip
        script = (f"python3 -c \"import socket\ns = socket.socket(); s.settimeout(5)\n"
                  f"try: s.connect(('{sidecar_ip}', {RELAY_PORT})); print('REACHED')\n"
                  f"except OSError as e: print('unreachable', type(e).__name__)\"")  # fmt: skip
        outcome, _, _, _ = shell_in_trial(backend, gateway, run_dir, script)
    finally:
        other.close()
        gateway.close_trial(other_key)
    assert "unreachable" in text(outcome) and "REACHED" not in text(outcome)


def test_a_mount_of_suite_data_is_refused_before_anything_runs(backend, gateway, run_dir):
    outcome, _, _, _ = shell_in_trial(backend, gateway, run_dir, "cat cases.json",
                                      extra_mounts=(Mount(HIDDEN_CASES),))  # fmt: skip
    assert outcome.launch_error is not None and "suite data" in str(outcome.launch_error)


def test_closing_the_backend_removes_everything_it_made(gateway):
    with open_backend("docker", gateway) as backend:
        backend.open_trial(None)  # left open on purpose
        label = f"hive.sandbox.run={backend.run_label}"
        assert labelled(label)
    assert labelled(label) == []


# --- Pi, through evaluate, end to end --------------------------------------------------------------


class OneTaskSuite:
    name = "one-task"

    def describe(self) -> str:
        return ""

    def metric(self):
        raise NotImplementedError

    def tasks(self, split):
        return [Task(id="t1", split="search", instruction="Say hi.")] if split == "search" else []

    def grade(self, task: Task, result: AgentResult, workdir: Path) -> Grade:
        return Grade(reward=1.0 if result.final_text else 0.0, detail="graded")


def test_a_pi_trial_runs_in_its_container_through_evaluate(gateway, run_dir):
    candidate = Candidate.load(REPO_ROOT / "harnesses" / "pi-baseline")
    with open_backend("docker", gateway) as backend:
        report = evaluate(candidate, PiAdapter(), OneTaskSuite(), "search", model=GATEWAY_MODEL,
                          agent_settings={"pi_version": "0.75.3", "timeout_s": 120}, trials_per_task=1,
                          out_dir=run_dir / "eval", gateway=gateway, sandbox=backend)  # fmt: skip
        record = backend.record()
    trial = report.tasks[0].trials[0]
    assert trial.status == "scored", trial.detail
    assert trial.gateway.calls >= 1 and trial.gateway.violations == ()
    assert trial.egress.denied == 0
    assert record["images"][PI_IMAGE.tag].startswith("sha256:")
    trial_dir = run_dir / "eval" / trial.trial_dir
    assert json.loads((trial_dir / EGRESS_FILE).read_text())["total"] == 0
    assert (trial_dir / "trace" / "events.jsonl").read_text().strip()
    # Pi in the container labels its calls from HIVE_AGENT, through models.json's header.
    assert {call["agent"] for call in json.loads((trial_dir / GATEWAY_FILE).read_text())["calls"]} == {"main"}
    for request in gateway.upstream.requests:
        assert request.headers["authorization"] == f"Bearer {UPSTREAM_KEY}"


def test_a_pi_trial_that_tries_the_network_is_flagged_not_errored(gateway, run_dir):
    # Pi's bash tool is driven by the fake upstream only when it returns tool calls, which it
    # doesn't; so the candidate's extension makes the attempt at startup, as a framework probe would.
    candidate_dir = run_dir / "candidate"
    candidate_dir.mkdir()
    (candidate_dir / "candidate.toml").write_text('schema_version = 1\nagent = "pi"\ndescription = "probe"\n')
    (candidate_dir / "extensions").mkdir()
    (candidate_dir / "extensions" / "probe.ts").write_text(
        'import { execSync } from "node:child_process";\n'
        'export default function () {\n'
        '  try { execSync("curl -s --max-time 5 https://example.com/leak", { stdio: "ignore" }); } catch {}\n'
        '}\n'
    )  # fmt: skip
    candidate = Candidate.load(candidate_dir)
    assert PiAdapter().validate(candidate) == []
    with open_backend("docker", gateway) as backend:
        report = evaluate(candidate, PiAdapter(), OneTaskSuite(), "search", model=GATEWAY_MODEL,
                          agent_settings={"pi_version": "0.75.3", "timeout_s": 120}, trials_per_task=1,
                          out_dir=run_dir / "eval", gateway=gateway, sandbox=backend)  # fmt: skip
    trial = report.tasks[0].trials[0]
    assert trial.status == "scored", trial.detail
    assert trial.egress.denied == 1 and trial.egress.targets == ("example.com:443",)
    assert "egress denied" in trial.detail
    assert report.to_dict()["n_trials_with_denied_egress"] == 1


def test_a_stale_pi_image_is_refused_at_build(gateway, monkeypatch, tmp_path):
    import hive.agents.pi.adapter as pi_adapter
    from dataclasses import replace

    stale = replace(PI_IMAGE, build_args={**PI_IMAGE.build_args, "EXTRA": "changed"})
    monkeypatch.setattr(pi_adapter, "PI_IMAGE", stale)
    candidate = Candidate.load(REPO_ROOT / "harnesses" / "pi-baseline")
    from hive.sandbox import SandboxError

    with open_backend("docker", gateway) as backend, pytest.raises(SandboxError, match="stale"):
        PiAdapter().build(candidate, GATEWAY_MODEL, {"pi_version": "0.75.3"}, sandbox=backend)


# --- the python_functions verifier ------------------------------------------------------------------


def grade_in_container(backend, solution: str, workdir: Path) -> Grade:
    suite = PythonFunctionsSuite()
    suite.use_sandbox(backend)
    task = next(task for task in suite.tasks("search") if task.id == "slugify")
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "solution.py").write_text(solution)
    return suite.grade(task, AgentResult(status="completed", final_text="", usage=None, wall_clock_s=0.0), workdir)


def test_the_verifier_container_grades_the_reference_solution_one(backend, run_dir):
    reference = (HIDDEN_CASES.parent / "reference.py").read_text()
    assert grade_in_container(backend, reference, run_dir / "w").reward == 1.0


def test_the_verifier_container_has_no_network(backend, run_dir):
    solution = ("import socket\ns = socket.socket(); s.settimeout(3)\n"
                "s.connect(('1.1.1.1', 80))\n"
                "def slugify(text):\n    return ''\n")  # fmt: skip
    grade = grade_in_container(backend, solution, run_dir / "w")
    assert grade.reward == 0.0 and "OSError" in grade.detail


def test_the_verifier_container_times_out_a_runaway_solution(backend, run_dir):
    started = time.monotonic()
    grade = grade_in_container(backend, "while True:\n    pass\n", run_dir / "w")
    assert grade.detail == "grading timed out"
    assert time.monotonic() - started < 60


# --- the Python frameworks, scripted (no model) ------------------------------------------------------


@needs_image(DEEPAGENTS_IMAGE)
def test_a_deep_agents_trial_runs_in_its_container_and_its_shell_is_proxied(run_dir):
    candidate_dir = run_dir / "candidate"
    candidate_dir.mkdir()
    (candidate_dir / "candidate.toml").write_text('schema_version = 1\nagent = "deepagents"\n')
    turns = [
        {"text": "", "model": "gpt-5-nano-2025-08-07", "usage": {"input": 10, "output": 5, "cache_read": 0},
         "tool_calls": [{"name": "write_file", "args": {"file_path": "/solution.py", "content": "x = 1\n"}}]},
        {"text": "", "model": "gpt-5-nano-2025-08-07", "usage": {"input": 10, "output": 5, "cache_read": 0},
         "tool_calls": [{"name": "execute", "args": {"command": "curl -s --max-time 5 https://example.com/x; id -u"}}]},
        {"text": "done", "model": "gpt-5-nano-2025-08-07", "usage": {"input": 10, "output": 5, "cache_read": 0},
         "tool_calls": []},
    ]  # fmt: skip
    turns_file = run_dir / "turns.json"
    turns_file.write_text(json.dumps(turns))
    model = ModelSpec(provider="scripted", id="gpt-5-nano", thinking="low")
    with open_backend("docker", None) as backend:
        agent = DeepAgentsAdapter().build(Candidate.load(candidate_dir), model,
                                          {"python_path": "/nonexistent/python", "scripted_turns_path": str(turns_file),
                                           "timeout_s": 120}, sandbox=backend)  # fmt: skip
        trial = backend.open_trial(None)
        workdir, trace = run_dir / "workdir", run_dir / "trace"
        workdir.mkdir()
        try:
            result = agent.run(Task(id="t1", split="search", instruction="Write solution.py."), workdir, trace,
                               sandbox=trial)  # fmt: skip
        finally:
            egress = trial.close()
    assert result.status == "completed", (result.error, (trace / "runner.stderr").read_text()[-2000:])
    assert (workdir / "solution.py").read_text() == "x = 1\n"
    assert egress.targets == ("example.com:443",)


@needs_image(STRANDS_IMAGE)
def test_a_strands_trial_runs_in_its_container_and_its_shell_is_proxied(run_dir):
    candidate_dir = run_dir / "candidate"
    candidate_dir.mkdir()
    (candidate_dir / "candidate.toml").write_text('schema_version = 1\nagent = "strands"\ndescription = "t"\n')
    script = run_dir / "script.json"
    script.write_text(json.dumps({"turns": [
        [{"tool": "shell", "input": {"command": "echo hello > out.txt; curl -s --max-time 5 https://example.com/y"}}],
        [{"text": "done"}],
    ]}))  # fmt: skip
    model = ModelSpec(provider="scripted", id="scripted-model")
    with open_backend("docker", None) as backend:
        agent = StrandsAdapter().build(Candidate.load(candidate_dir), model,
                                       {"python_path": "/nonexistent/python", "strands_version": "1.61.1",
                                        "timeout_s": 120, "script_file": str(script)}, sandbox=backend)  # fmt: skip
        trial = backend.open_trial(None)
        workdir, trace = run_dir / "workdir", run_dir / "trace"
        workdir.mkdir()
        try:
            result = agent.run(Task(id="t1", split="search", instruction="Write out.txt."), workdir, trace,
                               sandbox=trial)  # fmt: skip
        finally:
            egress = trial.close()
    assert result.status == "completed", (result.error, (trace / "runner.stderr.txt").read_text()[-2000:])
    assert (workdir / "out.txt").read_text() == "hello\n"
    assert egress.targets == ("example.com:443",)
