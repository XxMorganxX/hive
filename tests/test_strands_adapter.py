"""Layer 1 for the Strands adapter: the controller side only, with no framework installed.

`python_path` points at a wrapper around tests/fakes/strands_fake_python.py, which answers
the version check and plays canned runner scenarios (trace.jsonl, result.json, child pgids).
The real runner is covered by tests/test_strands_runner.py.
"""

import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path

import pytest

import hive.agents.strands.adapter as strands_adapter
from hive.agents.strands import StrandsAdapter
from hive.agents.strands.adapter import RUNNER, StrandsAgent, StrandsVersionMismatch, check_strands_version
from hive.candidate import Candidate
from hive.contracts import LIFECYCLE_POINTS, Agent, AgentAdapter, ExtensionSpec, ModelEndpoint, ModelSpec, Task
from hive.extensions import render_extension_guide

FAKE_PYTHON = Path(__file__).parent / "fakes" / "strands_fake_python.py"
MODEL = ModelSpec(provider="openai", id="gpt-5-nano", thinking="low")
TASK = Task(id="t1", split="search", instruction="What is 6 * 7? End with ANSWER: <x>.")
# Variables a shell or the interpreter adds on its own, not the adapter.
INTERPRETER_NOISE = {"PWD", "SHLVL", "_", "OLDPWD", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
# The controller's provider key (a placeholder), which must never reach a trial.
FAKE_KEY = "sk-test-not-a-real-key"
# What the controller passes for every real provider: the model gateway and a per-trial token.
# Nothing listens on it; the fake interpreter only records what it was given.
ENDPOINT = ModelEndpoint(base_url="http://127.0.0.1:9/v1", api_key="trial-token-placeholder-0123456789")


@pytest.fixture(autouse=True)
def fake_api_key(monkeypatch):
    """Every test runs with a placeholder key, so a developer's real key can never reach a trace dir."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def write_candidate(root: Path, valves: str = "", files: dict[str, str] | None = None, agent: str = "strands") -> Candidate:
    root.mkdir(parents=True, exist_ok=True)
    (root / "candidate.toml").write_text(
        f'schema_version = 1\nagent = "{agent}"\ndescription = "test"\n\n[valves]\n{valves}'
    )
    for relative, text in (files or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return Candidate.load(root)


GOOD_EXTENSION = '''
from strands.hooks import BeforeToolCallEvent
from strands.plugins import Plugin, hook


class Guard(Plugin):
    name = "guard"

    @hook
    def check(self, event: BeforeToolCallEvent) -> None:
        pass


def extension():
    return Guard()
'''


def skill_md(name: str | None = "plan", description: str | None = "Use when planning.") -> str:
    lines = ["---"]
    if name is not None:
        lines.append(f"name: {name}")
    if description is not None:
        lines.append(f"description: {description}")
    return "\n".join([*lines, "---", "", "# Steps"]) + "\n"


@pytest.fixture
def fake_python(tmp_path):
    """Returns a function making a fake interpreter that plays one scenario."""

    def make(scenario: str = "completed", version: str = "1.61.1") -> Path:
        wrapper = tmp_path / f"python-{scenario}-{version}"
        wrapper.write_text(
            "#!/bin/sh\n"
            f'exec "{sys.executable}" "{FAKE_PYTHON}" --fake-scenario {scenario} --fake-version {version} "$@"\n'
        )
        wrapper.chmod(0o755)
        return wrapper

    return make


def settings(python_path: Path, **overrides) -> dict:
    return {"python_path": str(python_path), "strands_version": "1.61.1", "timeout_s": 30, **overrides}


def build_agent(candidate: Candidate, python_path: Path, model: ModelSpec = MODEL, **overrides) -> StrandsAgent:
    return StrandsAdapter().build(candidate, model, settings(python_path, **overrides))


def run(agent: StrandsAgent, tmp_path: Path, task: Task = TASK, endpoint: ModelEndpoint | None = ENDPOINT):
    """One trial, called the way the controller calls it: endpoint as a keyword, only when there is one."""
    workdir = tmp_path / "work"
    workdir.mkdir(exist_ok=True)
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir(exist_ok=True)
    extra = {"endpoint": endpoint} if endpoint is not None else {}
    return agent.run(task, workdir, trace_dir, **extra), workdir, trace_dir


def record(trace_dir: Path) -> dict:
    return json.loads((trace_dir / "fake_record.json").read_text())


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    status = os.popen(f"ps -o stat= -p {pid}").read().strip()
    return bool(status) and not status.startswith("Z")


def wait_dead(pid: int, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


# --- protocol conformance ---------------------------------------------------------------


def test_adapter_satisfies_agent_adapter_protocol():
    adapter = StrandsAdapter()
    assert isinstance(adapter, AgentAdapter)
    assert adapter.name == "strands"


def test_built_agent_satisfies_agent_protocol(tmp_path, fake_python):
    assert isinstance(build_agent(write_candidate(tmp_path / "c"), fake_python()), Agent)


def test_adapter_accepts_settings_in_constructor(tmp_path, fake_python):
    adapter = StrandsAdapter(settings(fake_python()))
    agent = adapter.build(write_candidate(tmp_path / "c"), MODEL, {})
    assert isinstance(agent, StrandsAgent)


def test_the_controller_side_imports_no_framework():
    source = Path(strands_adapter.__file__).read_text()
    assert "import strands" not in source and "from strands" not in source


def test_the_runner_never_imports_hive():
    source = RUNNER.read_text()
    assert "import hive" not in source and "from hive" not in source


# --- validate ---------------------------------------------------------------------------


def test_minimal_candidate_is_valid(tmp_path):
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c")) == []


def test_full_candidate_is_valid(tmp_path):
    candidate = write_candidate(
        tmp_path / "c",
        valves='tools = ["shell", "file_editor", "python_repl"]\nconversation_window = 20\n',
        files={
            "SYSTEM.md": "You are careful.",
            "README.md": "notes",
            "extensions/guard.py": GOOD_EXTENSION,
            "skills/plan/SKILL.md": skill_md(),
        },
    )
    assert StrandsAdapter().validate(candidate) == []


def test_validate_rejects_another_adapters_candidate(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", agent="pi"))
    assert any("expected 'strands'" in problem for problem in problems)


def test_validate_rejects_unknown_top_level_entry(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"tools/x.py": "pass"}))
    assert any("unknown top-level entry 'tools'" in problem for problem in problems)


def test_validate_rejects_unknown_valve(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves="temperature = 0.2\n"))
    assert any("unknown valve 'temperature'" in problem for problem in problems)


def test_validate_rejects_tools_that_are_not_a_list(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves='tools = "shell"\n'))
    assert any("valve 'tools'" in problem for problem in problems)


def test_validate_rejects_a_blank_tool_name(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves='tools = ["shell", " "]\n'))
    assert any("invalid tool name" in problem for problem in problems)


def test_validate_rejects_a_non_positive_conversation_window(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves="conversation_window = 0\n"))
    assert any("conversation_window" in problem for problem in problems)


def test_validate_rejects_an_empty_system_prompt(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"SYSTEM.md": "  \n"}))
    assert any("SYSTEM.md is empty" in problem for problem in problems)


def test_validate_rejects_an_extension_directory_without_an_init_file(tmp_path):
    files = {"extensions/sub/guard.py": GOOD_EXTENSION}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("extensions/sub" in problem and "__init__.py" in problem for problem in problems)


def test_validate_rejects_a_non_python_file_in_extensions(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"extensions/guard.ts": "x"}))
    assert any("must end in .py" in problem for problem in problems)


def test_validate_rejects_an_extension_with_a_syntax_error(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"extensions/guard.py": "def (:\n"}))
    assert any("extensions/guard.py" in problem and "syntax error" in problem for problem in problems)


def test_validate_rejects_an_extension_without_an_entry_function(tmp_path):
    files = {"extensions/guard.py": "x = 1\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("top-level function extension()" in problem for problem in problems)


def test_validate_rejects_an_async_entry_function(tmp_path):
    files = {"extensions/guard.py": "async def extension():\n    return None\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("must not be async" in problem for problem in problems)


def test_validate_rejects_an_entry_function_with_required_arguments(tmp_path):
    files = {"extensions/guard.py": "def extension(agent):\n    return None\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("no arguments" in problem for problem in problems)


def test_validate_never_runs_extension_code(tmp_path):
    marker = tmp_path / "ran"
    source = f"open({str(marker)!r}, 'w').write('x')\n\ndef extension():\n    return None\n"
    StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"extensions/guard.py": source}))
    assert not marker.exists()


@pytest.mark.parametrize(
    "source, needle",
    [
        ("from strands.models.bedrock import BedrockModel\n", "strands.models"),
        ("import strands._middleware\n", "strands._middleware"),
        ("from strands.models.routing import ModelRouter\n", "strands.models"),
        ("import openai\n", "openai"),
        ("def f(event):\n    event.agent.model = None\n", ".model"),
        ("def f(agent):\n    agent.model.update_config(model_id='x')\n", "update_config"),
    ],
)
def test_validate_rejects_extension_code_that_could_switch_the_model(tmp_path, source, needle):
    files = {"extensions/guard.py": source + "\ndef extension():\n    return None\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("extensions/guard.py" in problem and needle in problem and "P3" in problem for problem in problems)


@pytest.mark.parametrize(
    "source",
    ["def f(agent):\n    agent.model = None\n", "def f(self):\n    self.agent.model = None\n",
     "def f(self):\n    self._agent._model_router = None\n", "def f(sub_agent):\n    sub_agent._aux_model = None\n",
     "def f(event):\n    event.agent.aux_model = None\n"],
)
def test_validate_rejects_assigning_the_model_of_an_agent(tmp_path, source):
    files = {"extensions/guard.py": source + "\ndef extension():\n    return None\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("P3" in problem for problem in problems)


@pytest.mark.parametrize(
    "source",
    ["class P:\n    def init_agent(self, agent):\n        self.model = agent.model.get_config().get('model_id')\n",
     "def f(stats):\n    stats.model = 'gpt-5-nano'\n"],
)
def test_validate_allows_a_plugins_own_attribute_named_model(tmp_path, source):
    files = {"extensions/guard.py": source + "\ndef extension():\n    return None\n"}
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files)) == []


def test_validate_allows_reading_the_model(tmp_path):
    source = "def f(event):\n    return event.agent.model.get_config()\n\ndef extension():\n    return None\n"
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"extensions/guard.py": source}))
    assert problems == []


@pytest.mark.parametrize("source, needle", [
    ("from strands.vended_tools import http_request\n", "http_request"),
    ("from strands.vended_tools import make_web_fetch\n", "web_fetch"),
    ("from strands.vended_tools.mcp_router import make_mcp_router\n", "mcp_router"),
    ("from strands.tools.mcp import MCPClient\n", "strands.tools.mcp"),
    ("import mcp\n", "mcp"),
    ("from strands.agent.a2a_agent import A2AAgent\n", "a2a"),
    ("from strands.session import FileSessionManager\n", "strands.session"),
], ids=["http_request", "web_fetch", "mcp_router", "mcp_client", "mcp", "a2a", "session_manager"])  # fmt: skip
def test_validate_rejects_extension_code_that_reaches_outside_the_trial(tmp_path, source, needle):
    files = {"extensions/guard.py": source + "\ndef extension():\n    return None\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any(needle in problem and "isolation" in problem for problem in problems), problems


def test_validate_allows_the_vended_tools_hive_offers(tmp_path):
    source = "from strands.vended_tools import make_notebook, shell, subagent\n\ndef extension():\n    return None\n"
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"extensions/guard.py": source})) == []


def test_validate_rejects_a_skill_directory_without_skill_md(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"skills/plan/notes.md": "x"}))
    assert any("'skills/plan' has no SKILL.md" in problem for problem in problems)


def test_validate_rejects_a_skill_without_a_description(tmp_path):
    files = {"skills/plan/SKILL.md": skill_md(description=None)}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("description" in problem for problem in problems)


def test_validate_rejects_a_skill_whose_name_differs_from_its_directory(tmp_path):
    files = {"skills/plan/SKILL.md": skill_md(name="planner")}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("must equal its directory name" in problem for problem in problems)


def test_validate_rejects_a_skill_name_strands_would_refuse(tmp_path):
    files = {"skills/Plan_It/SKILL.md": skill_md(name="Plan_It")}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("lowercase" in problem for problem in problems)


def test_validate_rejects_loose_files_in_skills(tmp_path):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files={"skills/notes.md": "x"}))
    assert any("skills/ may only contain skill directories" in problem for problem in problems)


def test_validate_never_raises_on_unreadable_candidate(tmp_path):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION})
    (tmp_path / "c" / "extensions" / "guard.py").write_bytes(b"\xff\xfe\x00bad")
    problems = StrandsAdapter().validate(candidate)
    assert problems  # reported, not raised


# --- settings ---------------------------------------------------------------------------


def test_build_rejects_unknown_settings(tmp_path, fake_python):
    with pytest.raises(ValueError, match="unknown Strands adapter settings: recursion_limit"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), recursion_limit=5)


def test_build_requires_python_path(tmp_path):
    with pytest.raises(ValueError, match="python_path"):
        StrandsAdapter().build(write_candidate(tmp_path / "c"), MODEL, {"strands_version": "1.61.1"})


def test_build_requires_a_strands_version_pin(tmp_path, fake_python):
    with pytest.raises(ValueError, match="strands_version"):
        StrandsAdapter().build(write_candidate(tmp_path / "c"), MODEL, {"python_path": str(fake_python())})


def test_build_needs_no_prices(tmp_path, fake_python):
    StrandsAdapter().build(write_candidate(tmp_path / "c"), MODEL,
                           {"python_path": str(fake_python()), "strands_version": "1.61.1"})  # fmt: skip


def test_build_rejects_the_retired_prices_setting_and_says_where_prices_live(tmp_path, fake_python):
    with pytest.raises(ValueError, match=r"prices.*\[model\] prices"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), prices={"input": 0.05, "output": 0.40})


@pytest.mark.parametrize("key, value", [("timeout_s", 0), ("timeout_s", True), ("term_grace_s", -1),
                                        ("max_turns", 0), ("max_turns", 2.5), ("max_model_attempts", 0)])  # fmt: skip
def test_build_rejects_bad_numeric_settings(tmp_path, fake_python, key, value):
    with pytest.raises(ValueError, match=key):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), **{key: value})


def test_build_rejects_an_invalid_candidate(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", valves="bogus = 1\n")
    with pytest.raises(ValueError, match="not a valid Strands candidate"):
        build_agent(candidate, fake_python())


def test_build_rejects_an_unsupported_provider(tmp_path, fake_python):
    with pytest.raises(ValueError, match="provider"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), model=ModelSpec(provider="bedrock", id="claude"))


def test_build_rejects_an_unknown_thinking_level(tmp_path, fake_python):
    model = ModelSpec(provider="openai", id="gpt-5-nano", thinking="extreme")
    with pytest.raises(ValueError, match="thinking"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), model=model)


def test_build_requires_a_script_for_the_scripted_provider(tmp_path, fake_python):
    with pytest.raises(ValueError, match="script_file"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), model=ModelSpec(provider="scripted", id="s"))


def test_build_rejects_a_script_for_a_real_provider(tmp_path, fake_python):
    with pytest.raises(ValueError, match="script_file"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(), script_file=str(tmp_path / "s.json"))


# --- version pin ------------------------------------------------------------------------


def test_build_accepts_the_pinned_version(tmp_path, fake_python):
    build_agent(write_candidate(tmp_path / "c"), fake_python(version="1.61.1"))


def test_build_raises_on_a_version_mismatch(tmp_path, fake_python):
    with pytest.raises(StrandsVersionMismatch, match="1.60.0 is installed but 1.61.1 is pinned"):
        build_agent(write_candidate(tmp_path / "c"), fake_python(version="1.60.0"))


def test_version_check_reports_a_missing_package(tmp_path, fake_python):
    with pytest.raises(StrandsVersionMismatch, match="PackageNotFoundError"):
        check_strands_version(str(fake_python(version="missing")), "1.61.1")


def test_version_check_reports_a_missing_interpreter(tmp_path):
    with pytest.raises(StrandsVersionMismatch, match="could not run"):
        check_strands_version(str(tmp_path / "no-such-python"), "1.61.1")


# --- argv and environment ---------------------------------------------------------------


def test_runs_the_runner_isolated_with_the_run_spec(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert record(trace_dir)["argv"] == ["-I", str(RUNNER), str(trace_dir / "run_spec.json")]


def test_runs_in_the_trial_workdir(tmp_path, fake_python):
    _, workdir, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert Path(record(trace_dir)["cwd"]).resolve() == workdir.resolve()


def test_environment_holds_only_what_the_run_needs(tmp_path, fake_python, monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "AKIA", "AWS_PROFILE": "prod", "SECRET_THING": "x",
                        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector", "OPENAI_BASE_URL": "http://evil",
                        "PYTHONPATH": "/evil"}.items():  # fmt: skip
        monkeypatch.setenv(name, value)
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    env = record(trace_dir)["env"]
    allowed = {"PATH", "HOME", "LANG", "AWS_EC2_METADATA_DISABLED", "AWS_CONFIG_FILE",
               "AWS_SHARED_CREDENTIALS_FILE", "OTEL_SDK_DISABLED",
               "HIVE_TRIAL_ID"}  # the process helper's trial marker, not the adapter's  # fmt: skip
    assert set(env) - INTERPRETER_NOISE <= allowed


def test_home_is_a_fresh_dir_under_the_trace_dir_not_the_controllers(tmp_path, fake_python, monkeypatch):
    controller_home = tmp_path / "controller-home"
    controller_home.mkdir()
    monkeypatch.setenv("HOME", str(controller_home))
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    home = Path(record(trace_dir)["env"]["HOME"])
    assert home == trace_dir.resolve() / "home"
    assert home.is_dir()


def test_the_version_check_does_not_get_the_controllers_home(tmp_path, monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen.update(kwargs["env"])
        return strands_adapter.subprocess.CompletedProcess(argv, 0, "1.61.1\n", "")

    monkeypatch.setenv("HOME", str(tmp_path / "controller-home"))
    monkeypatch.setattr(strands_adapter.subprocess, "run", fake_run)
    check_strands_version("python", "1.61.1")
    assert seen.get("HOME") != str(tmp_path / "controller-home")


def test_the_providers_key_is_never_in_the_runners_environment(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert record(trace_dir)["env_has_openai_key"] is False


def test_the_endpoint_goes_to_the_runner_on_stdin(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    stdin = record(trace_dir)["stdin"]
    assert stdin["keys"] == ["endpoint"]
    assert stdin["endpoint"] == {"base_url": ENDPOINT.base_url, "api_key": fingerprint(ENDPOINT.api_key)}


def test_the_controllers_provider_key_is_never_sent_to_the_runner(tmp_path, fake_python):
    # OPENAI_API_KEY is set in the controller (the autouse fixture): only the gateway may use it.
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert fingerprint(FAKE_KEY) not in record(trace_dir)["stdin"]["string_fingerprints"]


def test_without_an_endpoint_the_runner_gets_none_and_still_no_key(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path, endpoint=None)
    stdin = record(trace_dir)["stdin"]
    assert stdin["keys"] == ["endpoint"]
    assert stdin["endpoint"] is None
    assert fingerprint(FAKE_KEY) not in stdin["string_fingerprints"]


def test_environment_blocks_aws_credential_discovery(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    env = record(trace_dir)["env"]
    assert env["AWS_EC2_METADATA_DISABLED"] == "true"
    assert env["AWS_CONFIG_FILE"] == os.devnull
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == os.devnull


def test_the_scripted_provider_gets_no_endpoint_and_no_key(tmp_path, fake_python):
    script = tmp_path / "script.json"
    script.write_text("{}")
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python(), model=ModelSpec(provider="scripted", id="s"),
                        script_file=str(script))  # fmt: skip
    _, _, trace_dir = run(agent, tmp_path, endpoint=None)
    assert record(trace_dir)["env_has_openai_key"] is False
    assert record(trace_dir)["stdin"]["endpoint"] is None
    assert fingerprint(FAKE_KEY) not in record(trace_dir)["stdin"]["string_fingerprints"]


@pytest.mark.parametrize("secret", [FAKE_KEY, ENDPOINT.api_key], ids=["provider_key", "trial_token"])
def test_no_secret_reaches_argv_or_the_run_spec(tmp_path, fake_python, secret):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert secret not in json.dumps(record(trace_dir)["argv"])
    assert secret not in (trace_dir / "run_spec.json").read_text()


@pytest.mark.parametrize("secret", [FAKE_KEY, ENDPOINT.api_key], ids=["provider_key", "trial_token"])
def test_no_secret_is_written_anywhere_under_the_trace_dir(tmp_path, fake_python, secret):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    leaked = [path.name for path in trace_dir.rglob("*") if path.is_file() and secret in path.read_text(errors="replace")]
    assert leaked == []


# --- the run spec -----------------------------------------------------------------------


def spec_of(trace_dir: Path) -> dict:
    return json.loads((trace_dir / "run_spec.json").read_text())


def test_run_spec_carries_the_model_and_its_reasoning_effort(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert spec_of(trace_dir)["model"] == {"provider": "openai", "id": "gpt-5-nano", "reasoning_effort": "low"}


def test_reasoning_effort_defaults_to_low(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python(), model=ModelSpec(provider="openai", id="gpt-5-nano"))
    _, _, trace_dir = run(agent, tmp_path)
    assert spec_of(trace_dir)["model"]["reasoning_effort"] == "low"


def test_run_spec_lists_every_extension_file(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION,
                                                       "extensions/other.py": GOOD_EXTENSION.replace("guard", "other")})  # fmt: skip
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    extensions = spec_of(trace_dir)["extensions"]
    assert [entry["path"] for entry in extensions] == ["extensions/guard.py", "extensions/other.py"]
    assert extensions[0]["file"] == str(candidate.root / "extensions" / "guard.py")


def test_run_spec_carries_the_tools_valve_with_default(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert spec_of(trace_dir)["tools"] == ["shell", "file_editor"]


def test_system_prompt_is_the_candidate_prompt_plus_the_absolute_workdir(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"SYSTEM.md": "You are careful."})
    _, workdir, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    prompt = spec_of(trace_dir)["system_prompt"]
    assert prompt.startswith("You are careful.")
    assert str(workdir.resolve()) in prompt


def test_system_prompt_without_system_md_still_names_the_workdir(tmp_path, fake_python):
    _, workdir, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert str(workdir.resolve()) in spec_of(trace_dir)["system_prompt"]


def test_run_spec_carries_limits(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python(), max_turns=7, max_model_attempts=2)
    _, _, trace_dir = run(agent, tmp_path)
    spec = spec_of(trace_dir)
    assert spec["max_turns"] == 7
    assert spec["retry"]["max_attempts"] == 2


# --- classification through the runner protocol ----------------------------------------


def test_completed_run_reports_text_and_the_traced_token_counts(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("completed")), tmp_path)
    assert result.status == "completed"
    assert result.final_text == "ANSWER: 42"
    assert result.usage.input_tokens == 300
    assert result.usage.output_tokens == 60
    assert result.usage.cache_read_tokens == 30


def test_the_adapter_prices_nothing_because_the_gateway_ledger_bills_the_run(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("completed")), tmp_path)
    assert result.usage.cost_usd == 0.0


def test_completed_run_carries_the_load_report(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION})
    result, _, _ = run(build_agent(candidate, fake_python("completed")), tmp_path)
    assert [(load.path, load.loaded) for load in result.load_report.extensions] == [("extensions/guard.py", True)]
    assert result.load_report.extensions[0].registered == ("before_tool_call", "tool:word_count")


def test_a_dated_model_snapshot_counts_as_the_model(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("completed_snapshot")), tmp_path)
    assert result.status == "completed"


def test_another_reported_model_is_model_mismatch(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("model_mismatch")), tmp_path)
    assert result.error_class == "model_mismatch"


@pytest.mark.parametrize(
    "scenario, error_class",
    [("harness_load_error", "harness_load_error"), ("extension_error", "extension_error"), ("quota", "quota"),
     ("provider_error", "provider_error"), ("step_limit", "agent_error"), ("unknown_error_class", "agent_error"),
     ("missing_final_text", "agent_error")],
)
def test_runner_errors_are_classified(tmp_path, fake_python, scenario, error_class):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION})
    result, _, _ = run(build_agent(candidate, fake_python(scenario)), tmp_path)
    assert result.status == "errored"
    assert result.error_class == error_class


def test_a_load_failure_reports_which_file_failed(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION})
    result, _, _ = run(build_agent(candidate, fake_python("harness_load_error")), tmp_path)
    load = result.load_report.extensions[0]
    assert (load.path, load.loaded) == ("extensions/guard.py", False)
    assert "NameError" in load.error


def test_a_runtime_throw_is_reported_with_its_path(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"extensions/guard.py": GOOD_EXTENSION})
    result, _, _ = run(build_agent(candidate, fake_python("extension_error")), tmp_path)
    assert any("extensions/guard.py" in error for error in result.load_report.runtime_errors)


def test_a_runner_crash_is_agent_error_with_stderr(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("crash")), tmp_path)
    assert result.error_class == "agent_error"
    assert "runner bug" in result.error
    assert result.usage.input_tokens == 100  # spend before the crash is still counted


def test_a_killed_runner_is_agent_error(tmp_path, fake_python):
    result, _, _ = run(build_agent(write_candidate(tmp_path / "c"), fake_python("killed")), tmp_path)
    assert result.error_class == "agent_error"
    assert "SIGKILL" in result.error


def test_a_missing_interpreter_is_agent_error_at_run_time(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python())
    broken = StrandsAgent(**{**agent.__dict__, "python_path": str(tmp_path / "gone")})
    result, _, _ = run(broken, tmp_path)
    assert result.error_class == "agent_error"
    assert "could not start" in result.error


# --- timeout and child reaping ----------------------------------------------------------


def test_timeout_stops_the_run_and_keeps_its_spend(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python("hang"), timeout_s=1, term_grace_s=0.5)
    started = time.monotonic()
    result, _, _ = run(agent, tmp_path)
    assert time.monotonic() - started < 15
    assert result.error_class == "timeout"
    assert result.usage.input_tokens == 100


def test_listed_child_process_groups_are_killed_after_the_run(tmp_path, fake_python):
    result, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python("orphan")), tmp_path)
    assert result.status == "completed"
    pid = int((trace_dir / "orphan.pid").read_text())
    try:
        assert wait_dead(pid)
    finally:
        if alive(pid):
            os.kill(pid, signal.SIGKILL)


def test_stale_result_files_from_an_earlier_run_are_removed(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python("crash"))
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir()
    (trace_dir / "result.json").write_text(json.dumps({"status": "completed", "final_text": "stale"}))
    result, _, _ = run(agent, tmp_path)
    assert result.status == "errored"


# --- extension spec ---------------------------------------------------------------------


def test_extension_spec_is_python_files_with_the_pinned_version():
    spec = StrandsAdapter().extension_spec()
    assert isinstance(spec, ExtensionSpec)
    assert spec.language == "python"
    assert spec.suffixes == (".py",)
    assert spec.framework_version == "strands-agents 1.61.1"


def test_extension_spec_states_the_entry_convention():
    assert "def extension()" in StrandsAdapter().extension_spec().entry_convention
    assert "Plugin" in StrandsAdapter().extension_spec().entry_convention


def test_extension_spec_covers_every_lifecycle_point_once():
    lifecycle = StrandsAdapter().extension_spec().lifecycle
    assert sorted(point.id for point in lifecycle) == sorted(LIFECYCLE_POINTS)


def test_every_lifecycle_point_names_its_native_api():
    for point in StrandsAdapter().extension_spec().lifecycle:
        assert point.support in ("supported", "partial", "unsupported")
        assert point.native_api and point.can_modify


def test_wrapping_the_model_call_is_unsupported():
    points = {point.id: point for point in StrandsAdapter().extension_spec().lifecycle}
    assert points["wrap_model_call"].support == "unsupported"


def test_extension_spec_forbids_switching_the_model():
    forbidden = " ".join(StrandsAdapter().extension_spec().forbidden)
    for api in ("agent.model", "strands._middleware", "ModelRouter", "BedrockModel"):
        assert api in forbidden


def test_extension_spec_api_reference_is_the_pinned_reference_file():
    spec = StrandsAdapter().extension_spec()
    reference = (Path(strands_adapter.__file__).parent / "EXTENSIONS_API.md").read_text()
    assert spec.api_reference == reference
    assert "1.61.1" in reference
    for name in ("class Plugin", "BeforeToolCallEvent", "AfterInvocationEvent", "def tool"):
        assert name in reference


def test_extension_spec_renders_into_a_guide_with_every_point():
    guide = render_extension_guide(StrandsAdapter().extension_spec())
    assert "not declared" not in guide
    for point_id in LIFECYCLE_POINTS:
        assert f"`{point_id}`" in guide


# --- describe_valves --------------------------------------------------------------------


def test_describe_valves_is_valves_md():
    assert StrandsAdapter().describe_valves() == (Path(strands_adapter.__file__).parent / "VALVES.md").read_text()


def test_describe_valves_covers_every_valve_and_file():
    text = StrandsAdapter().describe_valves()
    for name in ("tools", "conversation_window", "SYSTEM.md", "extensions/", "skills/", "README.md"):
        assert name in text


def test_describe_valves_says_the_model_and_thinking_are_fixed():
    text = StrandsAdapter().describe_valves()
    assert "model" in text and "thinking" in text and "model_mismatch" in text


def test_describe_valves_points_to_the_extension_guide():
    text = StrandsAdapter().describe_valves()
    assert "def extension()" in text
    assert "extension guide" in text.lower()


# --- shipped seed -----------------------------------------------------------------------


def test_the_baseline_seed_is_valid():
    repo_root = Path(__file__).resolve().parents[1]
    seed = Candidate.load(repo_root / "harnesses" / "strands-baseline")
    assert seed.agent == "strands"
    assert StrandsAdapter().validate(seed) == []
    assert not (seed.root / "extensions").exists()


# --- the full surface: extension packages -------------------------------------------------

PACKAGE_INIT = '''
from strands.plugins import Plugin

from .rules import BLOCKED


class Policy(Plugin):
    name = "policy"


def extension():
    return Policy()
'''


def test_an_extension_package_with_helpers_and_data_is_valid(tmp_path):
    files = {"extensions/policy/__init__.py": PACKAGE_INIT, "extensions/policy/rules.py": "BLOCKED = ['rm']\n",
             "extensions/policy/data/words.json": "[]"}  # fmt: skip
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files)) == []


def test_validate_checks_every_module_of_a_package_for_model_switching(tmp_path):
    files = {"extensions/policy/__init__.py": PACKAGE_INIT, "extensions/policy/rules.py": "import openai\nBLOCKED = []\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("extensions/policy/rules.py" in problem and "openai" in problem and "P3" in problem for problem in problems)


def test_a_package_helper_needs_no_entry_function(tmp_path):
    files = {"extensions/policy/__init__.py": PACKAGE_INIT, "extensions/policy/rules.py": "BLOCKED = []\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert not any("rules.py" in problem for problem in problems)


def test_a_package_init_without_an_entry_function_is_rejected(tmp_path):
    files = {"extensions/policy/__init__.py": "x = 1\n"}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("extensions/policy/__init__.py" in problem and "extension()" in problem for problem in problems)


def test_an_extension_file_and_package_with_the_same_name_are_rejected(tmp_path):
    files = {"extensions/policy/__init__.py": PACKAGE_INIT, "extensions/policy.py": GOOD_EXTENSION}
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("'policy'" in problem and "both" in problem for problem in problems)


def test_run_spec_names_a_package_by_its_directory(tmp_path, fake_python):
    files = {"extensions/policy/__init__.py": PACKAGE_INIT, "extensions/policy/rules.py": "BLOCKED = []\n"}
    candidate = write_candidate(tmp_path / "c", files=files)
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert spec_of(trace_dir)["extensions"] == [
        {"path": "extensions/policy", "file": str(candidate.root / "extensions" / "policy")}]  # fmt: skip


# --- the full surface: [valves.context] -----------------------------------------------------


def context_valves(body: str) -> str:
    return f"\n[valves.context]\n{body}"


@pytest.mark.parametrize("body", [
    ('manager = "sliding_window"\nwindow_size = 12\nshould_truncate_results = false\nper_turn = 3\npin_first = 1\n'
     "proactive_compression = 0.6\n"),
    'manager = "sliding_window"\nper_turn = true\nproactive_compression = true\n',
    ('manager = "summarizing"\nsummary_ratio = 0.5\npreserve_recent_messages = 6\npin_first = 2\n'
     'summarization_system_prompt = "Summarize tersely."\nproactive_compression = 0.8\n'),
    'manager = "null"\n',
    'manager = "auto"\n',
    'manager = "agentic"\n',
    'manager = "pipeline"\nstrategies = ["large_tool_offloading", "overflow_protection"]\nstash = false\n',
], ids=["sliding_window", "sliding_window_flags", "summarizing", "null", "auto", "agentic", "pipeline"])  # fmt: skip
def test_every_context_manager_kind_with_its_parameters_is_valid(tmp_path, body):
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", valves=context_valves(body))) == []


@pytest.mark.parametrize("body, needle", [
    ('manager = "fifo"\n', "manager"),
    ('manager = "null"\nwindow_size = 10\n', "window_size"),
    ('manager = "sliding_window"\nsummary_ratio = 0.3\n', "summary_ratio"),
    ('manager = "auto"\nstrategies = ["overflow_protection"]\n', "strategies"),
    ("window_size = -1\n", "window_size"),
    ("per_turn = 0\n", "per_turn"),
    ("pin_first = 1.5\n", "pin_first"),
    ("proactive_compression = 1.5\n", "proactive_compression"),
    ('manager = "summarizing"\nsummary_ratio = 0.9\n', "summary_ratio"),
    ('manager = "summarizing"\nsummarization_system_prompt = " "\n', "summarization_system_prompt"),
    ('manager = "pipeline"\nstrategies = ["shrink_everything"]\n', "strategies"),
    ('manager = "pipeline"\nstrategies = []\n', "strategies"),
    ('manager = "pipeline"\nstrategies = ["overflow_protection"]\nstash = "yes"\n', "stash"),
], ids=["unknown_manager", "key_of_another_kind", "summarizing_key_on_sliding", "pipeline_key_on_auto",
        "negative_window", "zero_per_turn", "fractional_pin", "threshold_above_one", "ratio_out_of_range",
        "blank_prompt", "unknown_preset", "no_strategies", "stash_not_bool"])  # fmt: skip
def test_validate_rejects_a_bad_context_valve(tmp_path, body, needle):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves=context_valves(body)))
    assert any("context" in problem and needle in problem for problem in problems), problems


def test_conversation_window_together_with_the_context_table_is_rejected(tmp_path):
    valves = "conversation_window = 20\n" + context_valves("window_size = 20\n")
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves=valves))
    assert any("conversation_window" in problem and "[valves.context]" in problem for problem in problems)


def test_run_spec_carries_the_context_valve(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", valves=context_valves('manager = "summarizing"\nsummary_ratio = 0.4\n'))
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert spec_of(trace_dir)["context"] == {"manager": "summarizing", "summary_ratio": 0.4}


def test_conversation_window_is_an_alias_for_a_sliding_window_size(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", valves="conversation_window = 12\n")
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert spec_of(trace_dir)["context"] == {"manager": "sliding_window", "window_size": 12}


def test_the_default_context_is_strands_own_sliding_window(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert spec_of(trace_dir)["context"] == {"manager": "sliding_window"}


# --- the full surface: [valves.tool_execution] ----------------------------------------------


def test_a_sequential_executor_with_background_tasks_is_valid(tmp_path):
    valves = ('\n[valves.tool_execution]\nexecutor = "sequential"\n\n[valves.tool_execution.background]\n'
              'max_concurrency = 2\ntimeout_s = 30\nalways = ["shell"]\nnever = ["file_editor"]\n')  # fmt: skip
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", valves=valves)) == []


@pytest.mark.parametrize("body, needle", [
    ('executor = "threads"\n', "executor"),
    ("workers = 2\n", "workers"),
    ("\n[valves.tool_execution.background]\nmax_concurrency = 0\n", "max_concurrency"),
    ("\n[valves.tool_execution.background]\nmax_concurrency = 99\n", "max_concurrency"),
    ("\n[valves.tool_execution.background]\ntimeout_s = 0\n", "timeout_s"),
    ('\n[valves.tool_execution.background]\nalways = "shell"\n', "always"),
    ("\n[valves.tool_execution.background]\nwait_for_completion = false\n", "wait_for_completion"),
], ids=["unknown_executor", "unknown_key", "zero_concurrency", "concurrency_above_cap", "zero_timeout",
        "names_not_a_list", "wait_is_locked"])  # fmt: skip
def test_validate_rejects_a_bad_tool_execution_valve(tmp_path, body, needle):
    valves = f"\n[valves.tool_execution]\n{body}"
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", valves=valves))
    assert any("tool_execution" in problem and needle in problem for problem in problems), problems


def test_run_spec_carries_tool_execution_with_the_background_timeout_capped_by_the_trial(tmp_path, fake_python):
    valves = ('\n[valves.tool_execution]\nexecutor = "sequential"\n\n[valves.tool_execution.background]\n'
              'max_concurrency = 2\ntimeout_s = 900\nnever = ["file_editor"]\n')  # fmt: skip
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c", valves=valves), fake_python(), timeout_s=30), tmp_path)
    assert spec_of(trace_dir)["tool_execution"] == {
        "executor": "sequential",
        "background": {"max_concurrency": 2, "timeout_s": 30, "always": [], "never": ["file_editor"], "agentic": None},
    }


def test_run_spec_tool_execution_defaults_to_concurrent_without_background(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert spec_of(trace_dir)["tool_execution"] == {"executor": "concurrent", "background": None}


# --- the full surface: vended tools and their descriptions ----------------------------------


def test_the_notebook_tool_is_a_vended_tool(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", valves='tools = ["shell", "notebook"]\n')
    assert StrandsAdapter().validate(candidate) == []
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert "notebook" in spec_of(trace_dir)["vended_tools"]


def test_a_tool_description_override_is_carried_to_the_runner(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", files={"tool_descriptions/shell.md": "Run one POSIX command.\n"})
    assert StrandsAdapter().validate(candidate) == []
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert spec_of(trace_dir)["tool_descriptions"] == {"shell": "Run one POSIX command."}


@pytest.mark.parametrize("files, needle", [
    ({"tool_descriptions/word_count.md": "x"}, "vended"),
    ({"tool_descriptions/python_repl.md": "x"}, "no agent"),
    ({"tool_descriptions/shell.md": "  \n"}, "empty"),
    ({"tool_descriptions/shell.txt": "x"}, ".md"),
    ({"tool_descriptions/sub/shell.md": "x"}, "directly"),
], ids=["not_vended", "unused_tool", "empty", "wrong_suffix", "nested"])  # fmt: skip
def test_validate_rejects_a_bad_tool_description(tmp_path, files, needle):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any("tool_descriptions" in problem and needle in problem for problem in problems), problems


# --- the full surface: declarative roles (agents-as-tools) ----------------------------------

REVIEWER_TOML = '''description = "Reviews a diff and lists the bugs it finds."
tools = ["shell"]
preserve_context = true
delegate = false

[context]
manager = "null"
'''


def test_a_role_with_a_prompt_and_agent_toml_is_valid(tmp_path):
    files = {"agents/reviewer/SYSTEM.md": "You review code.", "agents/reviewer/agent.toml": REVIEWER_TOML}
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files)) == []


def test_a_role_needs_only_its_prompt(tmp_path):
    files = {"agents/reviewer/SYSTEM.md": "You review code."}
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files)) == []


@pytest.mark.parametrize("files, needle", [
    ({"agents/reviewer/agent.toml": 'description = "x"\n'}, "SYSTEM.md"),
    ({"agents/reviewer/SYSTEM.md": " \n"}, "empty"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": 'model = "gpt-4o"\n'}, "P3"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": "turns = 3\n"}, "turns"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": "tools = [1]\n"}, "tools"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": "preserve_context = 1\n"}, "preserve_context"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": "[context]\nmanager = 'fifo'\n"}, "manager"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": "description = [\n"}, "TOML"),
    ({"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/notes.md": "x"}, "notes.md"),
    ({"agents/Bad Name/SYSTEM.md": "x"}, "role names"),
    ({"agents/shell/SYSTEM.md": "x"}, "shell"),
    ({"agents/main/SYSTEM.md": "x"}, "main"),
    ({"agents/SYSTEM.md": "x"}, "directories"),
    ({"agents/a/SYSTEM.md": "x", "agents/b/SYSTEM.md": "x", "agents/b/agent.toml": 'tools = ["a"]\n'}, "role"),
], ids=["no_prompt", "empty_prompt", "model_key", "unknown_key", "bad_tools", "bad_preserve_context",
        "bad_context", "bad_toml", "stray_file", "bad_name", "vended_tool_name", "reserved_main", "loose_file",
        "role_calls_role"])  # fmt: skip
def test_validate_rejects_a_bad_role(tmp_path, files, needle):
    problems = StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files))
    assert any(needle in problem for problem in problems), problems


def test_run_spec_carries_each_role_with_the_workdir_note(tmp_path, fake_python):
    files = {"agents/reviewer/SYSTEM.md": "You review code.", "agents/reviewer/agent.toml": REVIEWER_TOML,
             "agents/planner/SYSTEM.md": "You plan."}  # fmt: skip
    candidate = write_candidate(tmp_path / "c", files=files)
    _, workdir, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    roles = spec_of(trace_dir)["roles"]
    assert [role["name"] for role in roles] == ["planner", "reviewer"]
    planner, reviewer = roles
    assert planner == {"name": "planner", "system_prompt": planner["system_prompt"], "description": None,
                       "tools": ["shell", "file_editor"], "context": {"manager": "sliding_window"},
                       "preserve_context": False, "delegate": False}  # fmt: skip
    assert reviewer["tools"] == ["shell"] and reviewer["preserve_context"] is True
    assert reviewer["context"] == {"manager": "null"}
    assert reviewer["description"] == "Reviews a diff and lists the bugs it finds."
    assert reviewer["system_prompt"].startswith("You review code.") and str(workdir.resolve()) in reviewer["system_prompt"]


def test_a_role_without_its_own_context_inherits_the_entry_agents(tmp_path, fake_python):
    candidate = write_candidate(tmp_path / "c", valves=context_valves('manager = "null"\n'),
                                files={"agents/planner/SYSTEM.md": "You plan."})  # fmt: skip
    _, _, trace_dir = run(build_agent(candidate, fake_python()), tmp_path)
    assert spec_of(trace_dir)["roles"][0]["context"] == {"manager": "null"}


def test_a_tool_description_may_target_a_tool_only_a_role_uses(tmp_path):
    files = {"agents/coder/SYSTEM.md": "You code.", "agents/coder/agent.toml": 'tools = ["python_repl"]\n',
             "tool_descriptions/python_repl.md": "Run Python."}  # fmt: skip
    assert StrandsAdapter().validate(write_candidate(tmp_path / "c", files=files)) == []


def test_run_spec_names_the_messages_dir_for_every_other_agent(tmp_path, fake_python):
    _, _, trace_dir = run(build_agent(write_candidate(tmp_path / "c"), fake_python()), tmp_path)
    assert spec_of(trace_dir)["messages_dir"] == str(trace_dir.resolve() / "messages")


def test_stale_per_agent_messages_from_an_earlier_run_are_removed(tmp_path, fake_python):
    agent = build_agent(write_candidate(tmp_path / "c"), fake_python())
    stale = tmp_path / "trace" / "messages" / "old.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("[]")
    run(agent, tmp_path)
    assert not stale.exists()


# --- the full surface: what the overseer reads ----------------------------------------------


def test_extension_spec_declares_python_packages_and_the_vendored_reference():
    spec = StrandsAdapter().extension_spec()
    assert spec.package_entries == ("__init__.py",)
    assert spec.reference_dir == Path(strands_adapter.__file__).parent / "reference"
    assert (spec.reference_dir / "README.md").is_file() and (spec.reference_dir / "NOTICE").is_file()


def test_extension_spec_forbids_aux_model_and_names_what_agents_are_refused():
    forbidden = " ".join(StrandsAdapter().extension_spec().forbidden)
    for name in ("aux_model", "session_manager", "memory_manager"):
        assert name in forbidden


def test_describe_valves_lists_topology_first():
    text = StrandsAdapter().describe_valves()
    topology = text.index("agents/<role>/")
    assert topology < text.index("[valves.context]") and topology < text.index("extensions/<name>")


def test_describe_valves_covers_every_new_file_and_table():
    text = StrandsAdapter().describe_valves()
    for name in ("agents/<role>/SYSTEM.md", "agents/<role>/agent.toml", "tool_descriptions/<tool>.md",
                 "[valves.context]", "[valves.tool_execution]", "notebook", "extensions/<name>/__init__.py",
                 "sliding_window", "summarizing", "pipeline", "agentic"):  # fmt: skip
        assert name in text, name


def test_describe_valves_not_editable_section_is_the_surface_locks():
    from hive.agents.strands.surface import STRANDS_SURFACE

    text = StrandsAdapter().describe_valves()
    assert STRANDS_SURFACE.render_locks() in text.split("## Not editable", 1)[1]


def test_validate_rejects_a_prompt_naming_an_extension_the_candidate_does_not_ship(tmp_path):
    candidate = write_candidate(tmp_path / "c", files={"SYSTEM.md": "The extensions/guard.py hook blocks rm."})
    problems = StrandsAdapter().validate(candidate)
    assert any("extensions/guard.py" in problem and "does not ship" in problem for problem in problems)
