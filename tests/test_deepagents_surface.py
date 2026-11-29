"""The Deep Agents surface classification and the vendored API reference, checked against the
pinned framework.

`DEEPAGENTS_SURFACE` must classify every native option at the pinned version (expose, lock with
its principle, or irrelevant), and VALVES.md must list the locks it names. The drift tests ask
the pinned venv itself which options exist and which files the reference copies; they skip
cleanly when `.venvs/deepagents` is absent (scripts/setup-framework-venvs.sh deepagents).
"""

import json
import subprocess
from pathlib import Path

import pytest

from hive.agents.deepagents import DeepAgentsAdapter
from hive.agents.deepagents.surface import DEEPAGENTS_SURFACE
from hive.agents.surface import Surface

REPO_ROOT = Path(__file__).resolve().parent.parent
VENV_PYTHON = REPO_ROOT / ".venvs" / "deepagents" / "bin" / "python"
REFERENCE = REPO_ROOT / "hive" / "agents" / "deepagents" / "reference"
needs_venv = pytest.mark.skipif(not VENV_PYTHON.is_file(), reason="no .venvs/deepagents; run scripts/setup-framework-venvs.sh deepagents")

# Every native option, as the pinned venv reports it: the parameters of create_deep_agent and of
# each built-in middleware and backend HIVE builds, the keys of each subagent spec, and the fields
# of the harness profile.
ENUMERATE_NATIVE_OPTIONS = r"""
import dataclasses, inspect, json
from deepagents import create_deep_agent, HarnessProfile, GeneralPurposeSubagentProfile
from deepagents.middleware.subagents import SubAgent, CompiledSubAgent, SubAgentMiddleware
from deepagents.middleware.async_subagents import AsyncSubAgent
from deepagents.middleware.filesystem import FilesystemMiddleware
from deepagents.middleware.summarization import SummarizationMiddleware, SummarizationToolMiddleware, TruncateArgsSettings
from deepagents.middleware.skills import SkillsMiddleware
from deepagents.middleware.memory import MemoryMiddleware
from deepagents.middleware.rubric import RubricMiddleware
from deepagents.backends import LocalShellBackend, CompositeBackend
from langchain.agents.middleware import TodoListMiddleware

def parameters(prefix, function):
    return [f"{prefix}.{name}" for name, parameter in inspect.signature(function).parameters.items()
            if name != "self" and parameter.kind is not inspect.Parameter.VAR_KEYWORD]

names = parameters("create_deep_agent", create_deep_agent)
for cls in (FilesystemMiddleware, SubAgentMiddleware, SummarizationMiddleware, SummarizationToolMiddleware,
            SkillsMiddleware, MemoryMiddleware, RubricMiddleware, TodoListMiddleware, LocalShellBackend,
            CompositeBackend):
    names += parameters(cls.__name__.lstrip("_").replace("DeepAgentsSummarization", "Summarization"), cls.__init__)
for typed in (SubAgent, CompiledSubAgent, AsyncSubAgent, TruncateArgsSettings):
    names += [f"{typed.__name__}.{key}" for key in typed.__annotations__]
for cls in (HarnessProfile, GeneralPurposeSubagentProfile):
    names += [f"{cls.__name__}.{field.name}" for field in dataclasses.fields(cls)]
print(json.dumps(names))
"""


def native_options() -> list[str]:
    completed = subprocess.run([str(VENV_PYTHON), "-I", "-c", ENUMERATE_NATIVE_OPTIONS], capture_output=True, text=True,
                               timeout=120)  # fmt: skip
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


def test_the_surface_is_a_surface_with_a_principle_on_every_lock():
    # Surface's own checks (a lock names P3, P12, isolation or run) ran when the table was built.
    assert isinstance(DEEPAGENTS_SURFACE, Surface)
    assert any(entry.status == "expose" for entry in DEEPAGENTS_SURFACE.entries)


def test_the_model_is_locked_everywhere_a_model_can_be_named():
    by_name = {entry.name: entry for entry in DEEPAGENTS_SURFACE.entries}
    for name in ("create_deep_agent.model", "SubAgent.model", "SummarizationMiddleware.model",
                 "SummarizationMiddleware.summarizer", "RubricMiddleware.model"):  # fmt: skip
        assert by_name[name].status == "lock" and by_name[name].reason.startswith("P3:"), name


def test_valves_doc_lists_every_lock_of_the_surface():
    doc = DeepAgentsAdapter().describe_valves()
    locks = DEEPAGENTS_SURFACE.render_locks()
    assert locks and locks in doc


@needs_venv
def test_every_native_option_of_the_pinned_framework_is_classified():
    assert DEEPAGENTS_SURFACE.unclassified(native_options()) == []


@needs_venv
def test_the_surface_classifies_nothing_the_pinned_framework_lacks():
    # A stale entry (an option a version bump removed) would document a lever that no longer exists.
    assert sorted({entry.name for entry in DEEPAGENTS_SURFACE.entries} - set(native_options())) == []


def vendored_sources() -> list[Path]:
    return sorted(path.relative_to(REFERENCE) for path in REFERENCE.rglob("*.py"))


def test_the_reference_vendors_the_api_the_overseer_needs():
    vendored = {path.as_posix() for path in vendored_sources()}
    for path in ("deepagents/graph.py", "deepagents/middleware/subagents.py", "deepagents/middleware/summarization.py",
                 "deepagents/profiles/harness/harness_profiles.py", "langchain/agents/middleware/types.py",
                 "langgraph/prebuilt/tool_node.py"):  # fmt: skip
        assert path in vendored, path
    notice = (REFERENCE / "README.md").read_text()
    for name in ("deepagents 0.7.28", "langchain 1.4.6", "langgraph 1.2.16", "MIT"):
        assert name in notice, name
    for path in vendored:
        assert path in notice, path


@needs_venv
def test_the_vendored_reference_matches_the_pinned_venv_byte_for_byte():
    site = subprocess.run([str(VENV_PYTHON), "-I", "-c", "import deepagents, pathlib; print(pathlib.Path(deepagents.__file__).parent.parent)"],
                          capture_output=True, text=True, timeout=60).stdout.strip()  # fmt: skip
    stale = [path.as_posix() for path in vendored_sources()
             if (REFERENCE / path).read_bytes() != (Path(site) / path).read_bytes()]  # fmt: skip
    assert stale == []
