"""The Docker sandbox's pure parts: argv, mounts, network wiring, egress-log parsing, image checks.

None of these tests need Docker. The ones that do are in test_sandbox_docker.py, marked `docker`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive.contracts import ModelEndpoint
from hive.sandbox import docker
from hive.sandbox.docker import (
    AGENT_LIMITS,
    EGRESS_ALIAS,
    PROXY_PORT,
    RELAY_PORT,
    ContainerRun,
    EgressRecord,
    Mount,
    SandboxError,
    container_endpoint,
    container_user,
    mount_args,
    parse_egress_log,
    proxy_environment,
    run_argv,
    sidecar_argv,
)
from hive.sandbox.images import ALL_IMAGES, PI_IMAGE, PYTHON_IMAGE, ImageSpec


def make_run(tmp_path: Path, **overrides) -> ContainerRun:
    workdir = tmp_path / "workdir"
    trace = tmp_path / "trace"
    candidate = tmp_path / "candidate"
    for path in (workdir, trace, candidate):
        path.mkdir(exist_ok=True)
    fields = dict(
        image=PI_IMAGE,
        argv=("pi", "--mode", "json", "hello world"),
        cwd=workdir,
        mounts=(Mount(workdir, writable=True), Mount(trace, writable=True), Mount(candidate)),
        stdout_path=trace / "stdout",
        stderr_path=trace / "stderr",
        timeout_s=30.0,
        env={"LANG": "C.UTF-8"},
    )
    fields.update(overrides)
    return ContainerRun(**fields)


def option_values(argv: list[str], option: str) -> list[str]:
    return [argv[index + 1] for index, value in enumerate(argv) if value == option]


# --- mounts ------------------------------------------------------------------------------------


def test_mounts_keep_the_host_path_and_mark_read_only(tmp_path):
    rw, ro = tmp_path / "rw", tmp_path / "ro"
    rw.mkdir()
    ro.mkdir()
    args = mount_args([Mount(rw, writable=True), Mount(ro)])
    assert args == [
        "--mount", f"type=bind,source={rw.resolve()},target={rw.resolve()}",
        "--mount", f"type=bind,source={ro.resolve()},target={ro.resolve()},readonly",
    ]  # fmt: skip


def test_a_relative_or_missing_mount_is_refused(tmp_path):
    with pytest.raises(SandboxError, match="absolute"):
        mount_args([Mount(Path("relative/dir"))])
    with pytest.raises(SandboxError, match="does not exist"):
        mount_args([Mount(tmp_path / "missing")])


def test_a_mount_path_with_a_comma_is_refused(tmp_path):
    odd = tmp_path / "a,b"
    odd.mkdir()
    with pytest.raises(SandboxError, match="comma"):
        mount_args([Mount(odd)])


@pytest.mark.parametrize("which", ["root", "home", "repo"])
def test_mounting_the_repo_the_home_dir_or_an_ancestor_is_refused(which):
    path = {"root": Path("/"), "home": Path.home(), "repo": docker.REPO_ROOT}[which]
    with pytest.raises(SandboxError, match="never mounted"):
        mount_args([Mount(path)])


def test_mounting_suite_data_is_refused_for_agents():
    # The suites' task data (hidden cases) lives under hive/; no agent mount may include it.
    with pytest.raises(SandboxError, match="never mounted"):
        mount_args([Mount(docker.REPO_ROOT / "hive")])


def test_a_single_file_inside_the_repo_can_be_mounted():
    runner = docker.REPO_ROOT / "hive" / "agents" / "deepagents" / "runner.py"
    assert mount_args([Mount(runner)])[1].endswith(",readonly")


def test_suite_data_directory_is_refused_even_below_hive():
    with pytest.raises(SandboxError, match="never mounted"):
        mount_args([Mount(docker.REPO_ROOT / "hive" / "suites" / "python_functions" / "tasks")])


# --- the agent container ------------------------------------------------------------------------


def test_run_argv_is_hardened_and_names_the_image_last(tmp_path):
    run = make_run(tmp_path)
    argv = run_argv(run, name="hive-t1-agent-1", network="hive-t1", user="501:20", labels={"hive.sandbox.run": "r"},
                    limits=AGENT_LIMITS, extra_env={})  # fmt: skip
    assert argv[:3] == ["docker", "run", "--name"]
    assert "--init" in argv and "--read-only" in argv
    assert option_values(argv, "--network") == ["hive-t1"]
    assert option_values(argv, "--user") == ["501:20"]
    assert option_values(argv, "--cap-drop") == ["ALL"]
    assert option_values(argv, "--security-opt") == ["no-new-privileges"]
    assert option_values(argv, "--workdir") == [str(run.cwd.resolve())]
    assert option_values(argv, "--label") == ["hive.sandbox.run=r"]
    assert option_values(argv, "--memory") == [AGENT_LIMITS.memory]
    assert option_values(argv, "--pids-limit") == [str(AGENT_LIMITS.pids)]
    assert option_values(argv, "--tmpfs")[0].startswith("/tmp:")
    assert "--rm" not in argv  # removed explicitly after the run, also on a timeout
    image_index = argv.index(PI_IMAGE.tag)
    assert argv[image_index + 1:] == list(run.argv)


def test_run_argv_attaches_stdin_only_when_there_is_input(tmp_path):
    without = run_argv(make_run(tmp_path), name="n", network="none", user="1:1", labels={}, limits=AGENT_LIMITS,
                       extra_env={})  # fmt: skip
    with_input = run_argv(make_run(tmp_path, stdin_text="-x"), name="n", network="none", user="1:1", labels={},
                          limits=AGENT_LIMITS, extra_env={})  # fmt: skip
    assert "--interactive" not in without
    assert "--interactive" in with_input


def test_run_argv_never_passes_the_host_path_and_defaults_home(tmp_path):
    run = make_run(tmp_path, env={"PATH": "/opt/homebrew/bin:/usr/bin", "LANG": "C.UTF-8"})
    argv = run_argv(run, name="n", network="none", user="1:1", labels={}, limits=AGENT_LIMITS, extra_env={})
    env = option_values(argv, "--env")
    assert not [entry for entry in env if entry.startswith("PATH=")]
    assert "LANG=C.UTF-8" in env
    assert f"HOME={docker.CONTAINER_HOME}" in env


def test_run_argv_keeps_an_explicit_home(tmp_path):
    run = make_run(tmp_path, env={"HOME": str(tmp_path / "trace" / "home")})
    env = option_values(run_argv(run, name="n", network="none", user="1:1", labels={}, limits=AGENT_LIMITS,
                                 extra_env={}), "--env")  # fmt: skip
    assert env == [f"HOME={tmp_path / 'trace' / 'home'}"]


def test_run_argv_adds_the_proxy_environment(tmp_path):
    argv = run_argv(make_run(tmp_path), name="n", network="hive-t1", user="1:1", labels={}, limits=AGENT_LIMITS,
                    extra_env=proxy_environment())  # fmt: skip
    env = option_values(argv, "--env")
    proxy = f"http://{EGRESS_ALIAS}:{PROXY_PORT}"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        assert f"{name}={proxy}" in env
    assert f"NO_PROXY={EGRESS_ALIAS}" in env
    assert "NODE_USE_ENV_PROXY=1" in env


def test_an_env_name_with_an_equals_sign_is_refused(tmp_path):
    with pytest.raises(SandboxError, match="environment"):
        run_argv(make_run(tmp_path, env={"A=B": "c"}), name="n", network="none", user="1:1", labels={},
                 limits=AGENT_LIMITS, extra_env={})  # fmt: skip


def test_container_user_is_the_host_user_and_never_root(monkeypatch):
    monkeypatch.setattr(docker.os, "getuid", lambda: 501)
    monkeypatch.setattr(docker.os, "getgid", lambda: 20)
    assert container_user() == "501:20"
    monkeypatch.setattr(docker.os, "getuid", lambda: 0)
    monkeypatch.setattr(docker.os, "getgid", lambda: 0)
    assert container_user() == docker.NOBODY


# --- the egress sidecar and the endpoint --------------------------------------------------------


def test_container_endpoint_points_at_the_relay_and_keeps_the_token():
    endpoint = ModelEndpoint(base_url="http://127.0.0.1:54321/v1", api_key="tok")
    assert container_endpoint(endpoint) == ModelEndpoint(base_url=f"http://{EGRESS_ALIAS}:{RELAY_PORT}/v1",
                                                         api_key="tok")  # fmt: skip


def test_sidecar_relays_only_to_the_gateway_port():
    argv = sidecar_argv(name="hive-t1-egress", labels={}, gateway_port=54321)
    assert option_values(argv, "--network") == ["bridge"]
    assert option_values(argv, "--user") == [docker.NOBODY]
    assert "--read-only" in argv
    assert argv[argv.index(PYTHON_IMAGE.tag) + 1:] == [
        "python", "-I", "-u", docker.EGRESS_SCRIPT_IN_CONTAINER, "--proxy-port", str(PROXY_PORT),
        "--relay-port", str(RELAY_PORT), "--gateway", f"{docker.HOST_FROM_CONTAINERS}:54321",
    ]  # fmt: skip
    mounts = option_values(argv, "--mount")
    assert mounts == [f"type=bind,source={docker.EGRESS_SCRIPT},target={docker.EGRESS_SCRIPT_IN_CONTAINER},readonly"]


def test_sidecar_without_a_gateway_only_denies():
    argv = sidecar_argv(name="n", labels={}, gateway_port=None)
    assert "--relay-port" not in argv and "--gateway" not in argv


def test_sidecar_never_gets_a_key():
    argv = sidecar_argv(name="n", labels={}, gateway_port=1)
    assert not [value for value in argv if "KEY" in value.upper() or "TOKEN" in value.upper()]


# --- egress log ----------------------------------------------------------------------------------


def log_lines(*events: dict) -> str:
    return "".join(json.dumps(event) + "\n" for event in events)


def test_parse_egress_log_counts_and_lists_denied_targets():
    text = log_lines(
        {"event": "ready", "proxy_port": PROXY_PORT},
        {"event": "denied", "method": "CONNECT", "target": "example.com:443"},
        {"event": "denied", "method": "GET", "target": "http://example.com/rubric"},
        {"event": "denied", "method": "CONNECT", "target": "example.com:443"},
    )
    record = parse_egress_log(text)
    assert record.total == 3
    assert record.targets == ("example.com:443", "http://example.com/rubric")
    assert record.ready


def test_parse_egress_log_ignores_noise_and_keeps_relay_errors():
    text = "garbage\n" + log_lines({"event": "relay_error", "error": "ConnectionRefusedError: x"}) + "[1, 2]\n"
    record = parse_egress_log(text)
    assert record.total == 0
    assert record.relay_errors == ("ConnectionRefusedError: x",)
    assert not record.ready


def test_parse_egress_log_caps_what_it_keeps_but_counts_everything(monkeypatch):
    monkeypatch.setattr(docker, "MAX_RECORDED_DENIALS", 2)
    text = log_lines(*({"event": "denied", "method": "GET", "target": f"http://h{n}/"} for n in range(5)))
    record = parse_egress_log(text)
    assert record.total == 5
    assert len(record.attempts) == 2


def test_egress_record_round_trips():
    record = parse_egress_log(log_lines({"event": "denied", "method": "CONNECT", "target": "x:443"}))
    assert EgressRecord.from_dict(json.loads(json.dumps(record.to_dict()))) == record


# --- images ---------------------------------------------------------------------------------------


def test_every_framework_image_hash_covers_its_inputs(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM x\n")
    lock = tmp_path / "lock"
    lock.write_text("a==1\n")
    spec = ImageSpec(name="t", tag="t:1", framework_version="1", dockerfile=dockerfile, context_files={"lock": lock})
    before = spec.source_sha256()
    lock.write_text("a==2\n")
    assert spec.source_sha256() != before


def test_shipped_images_have_their_inputs_in_the_repo():
    for spec in ALL_IMAGES.values():
        if spec.built:
            assert spec.dockerfile.is_file()
            for source in spec.context_files.values():
                assert source.is_file(), source
            spec.source_sha256()


def test_base_images_are_pinned_by_digest():
    for spec in ALL_IMAGES.values():
        assert "@sha256:" in spec.tag or spec.built
    assert "@sha256:" in PI_IMAGE.build_args["BASE_IMAGE"]


def test_framework_image_versions_match_the_adapter_pins():
    import hive.agents.deepagents.adapter as deepagents_adapter
    import hive.agents.strands.adapter as strands_adapter
    from hive.sandbox.images import DEEPAGENTS_IMAGE, STRANDS_IMAGE

    assert DEEPAGENTS_IMAGE.framework_version == deepagents_adapter.DEEPAGENTS_VERSION
    assert STRANDS_IMAGE.framework_version == strands_adapter.checked_strands_version()
    assert PI_IMAGE.framework_version == "0.75.3"


def test_build_argv_passes_every_build_arg_and_the_source_hash(tmp_path):
    from hive.sandbox.build import build_argv

    argv = build_argv(PI_IMAGE, tmp_path)
    args = option_values(argv, "--build-arg")
    assert f"BASE_IMAGE={PI_IMAGE.build_args['BASE_IMAGE']}" in args
    assert f"FRAMEWORK_VERSION={PI_IMAGE.framework_version}" in args
    assert f"HIVE_SOURCE_SHA256={PI_IMAGE.source_sha256()}" in args
    assert option_values(argv, "--tag") == [PI_IMAGE.tag]
    assert argv[-1] == str(tmp_path)


def test_check_image_refuses_a_missing_or_stale_image(monkeypatch):
    backend = docker.DockerBackend(gateway_port=None, run_label="test")
    monkeypatch.setattr(backend, "_inspect_image", lambda tag: None)
    with pytest.raises(SandboxError, match="build-images"):
        backend.check_image(PI_IMAGE)
    stale = {"Id": "sha256:abc", "Config": {"Labels": {"hive.source.sha256": "old", "hive.framework.version": "0.75.3"}}}
    monkeypatch.setattr(backend, "_inspect_image", lambda tag: stale)
    with pytest.raises(SandboxError, match="stale"):
        backend.check_image(PI_IMAGE)


def test_check_image_records_the_id_of_a_current_image(monkeypatch):
    backend = docker.DockerBackend(gateway_port=None, run_label="test")
    current = {"Id": "sha256:abc", "Config": {"Labels": {"hive.source.sha256": PI_IMAGE.source_sha256(),
                                                         "hive.framework.version": "0.75.3"}}}  # fmt: skip
    monkeypatch.setattr(backend, "_inspect_image", lambda tag: current)
    info = backend.check_image(PI_IMAGE)
    assert info.id == "sha256:abc"
    assert backend.record()["images"] == {PI_IMAGE.tag: "sha256:abc"}


def test_a_base_image_needs_only_to_be_present(monkeypatch):
    backend = docker.DockerBackend(gateway_port=None, run_label="test")
    monkeypatch.setattr(backend, "_inspect_image", lambda tag: {"Id": "sha256:base", "Config": {"Labels": None}})
    assert backend.check_image(PYTHON_IMAGE).id == "sha256:base"
