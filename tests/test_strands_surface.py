"""The Strands adapter's surface classification and vendored reference, against the pinned SDK.

STRANDS_SURFACE (hive/agents/strands/surface.py) classifies every native option of
strands-agents at the pinned version as expose, lock (with its principle) or irrelevant. The
drift tests enumerate the installed SDK in .venvs/strands, so a version bump can't add an
option nobody has classified, and check that the reference vendored for the overseer is a
byte-for-byte copy of the installed source. Those skip cleanly without the venv.
"""

import json
import subprocess
from pathlib import Path

import pytest

from hive.agents.strands import adapter as strands_adapter
from hive.agents.strands.surface import STRANDS_SURFACE
from hive.agents.strands.vendor_reference import reference_sources

REPO_ROOT = Path(__file__).resolve().parents[1]
STRANDS_PYTHON = REPO_ROOT / ".venvs" / "strands" / "bin" / "python"
REFERENCE_DIR = REPO_ROOT / "hive" / "agents" / "strands" / "reference"
needs_venv = pytest.mark.skipif(not STRANDS_PYTHON.exists(), reason="the Strands venv is not built (.venvs/strands)")

# Prints {"options": [...], "package_dir": str, "presets": [...], "vended_tools": [...],
# "context_parameters": {class: [...]}}: every native option, named as STRANDS_SURFACE names them.
ENUMERATE = r'''
import inspect, json, pkgutil, typing
import strands, strands.multiagent, strands.vended_plugins, strands.vended_tools, strands.vended_interventions
import strands.agent.conversation_manager as conversation_managers
import strands.hooks.events as events
from strands import Agent
from strands.background_tasks import BackgroundTasksConfig
from strands.hooks.registry import BaseHookEvent
from strands.tools import executors
from strands._context_manager.context_manager import CONTEXT_MANAGER_PRESETS, ContextManager
from strands._context_manager.presets import STRATEGY_PRESET_NAMES

def parameters(function):
    return [name for name, parameter in inspect.signature(function).parameters.items()
            if name != "self" and parameter.kind not in (parameter.VAR_KEYWORD, parameter.VAR_POSITIONAL)]

def modules(package):
    return [module.name for module in pkgutil.iter_modules(package.__path__) if not module.name.startswith("_")]

options = [f"Agent.{name}" for name in parameters(Agent.__init__)]
options += [f"Agent.__call__.{name}" for name in parameters(Agent.__call__)]
options += [f"Agent.as_tool.{name}" for name in parameters(Agent.as_tool)]
context_parameters = {}
for name in conversation_managers.__all__:
    cls = getattr(conversation_managers, name)
    if inspect.isclass(cls) and issubclass(cls, conversation_managers.ConversationManager):
        options.append(name)
        context_parameters[name] = parameters(cls.__init__)
        options += [f"{name}.{parameter}" for parameter in context_parameters[name]]
options += [f"context_manager:{preset}" for preset in CONTEXT_MANAGER_PRESETS]
options += [f"ContextManager.{name}" for name in parameters(ContextManager.__init__)]
options += [f"context_strategy:{name}" for name in STRATEGY_PRESET_NAMES]
options += [f"BackgroundTasksConfig.{key}" for key in typing.get_type_hints(BackgroundTasksConfig)]
options += [f"tools.executors.{name}" for name in executors.__all__ if inspect.isclass(getattr(executors, name))]
options += [f"event:{name}" for name, cls in vars(events).items()
            if inspect.isclass(cls) and issubclass(cls, BaseHookEvent) and cls.__module__ == events.__name__]
options += [f"vended_tools.{name}" for name in modules(strands.vended_tools)]
options += [f"vended_plugins.{name}" for name in modules(strands.vended_plugins)]
options += [f"vended_interventions.{name}" for name in modules(strands.vended_interventions)]
options += [f"multiagent.{name}" for name in strands.multiagent.__all__]
print(json.dumps({"options": options, "package_dir": str(strands.__path__[0]), "presets": list(STRATEGY_PRESET_NAMES),
                  "vended_tools": modules(strands.vended_tools), "context_parameters": context_parameters}))
'''

# The families ENUMERATE covers: an entry under one of these prefixes must exist natively.
ENUMERATED_PREFIXES = ("Agent.", "SlidingWindowConversationManager", "SummarizingConversationManager",
                       "NullConversationManager", "ConversationManager", "context_manager:", "ContextManager.",
                       "context_strategy:", "BackgroundTasksConfig.", "tools.executors.", "event:", "vended_tools.",
                       "vended_plugins.", "vended_interventions.", "multiagent.")  # fmt: skip


@pytest.fixture(scope="module")
def native() -> dict:
    completed = subprocess.run([str(STRANDS_PYTHON), "-I", "-c", ENUMERATE], capture_output=True, text=True,
                               timeout=120, check=False)  # fmt: skip
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


@needs_venv
def test_every_native_option_of_the_pinned_strands_is_classified(native):
    assert STRANDS_SURFACE.unclassified(native["options"]) == []


@needs_venv
def test_the_surface_names_no_option_the_pinned_strands_lacks(native):
    stale = [entry.name for entry in STRANDS_SURFACE.entries
             if entry.name.startswith(ENUMERATED_PREFIXES) and entry.name not in native["options"]]  # fmt: skip
    assert stale == []


@needs_venv
def test_the_adapters_copies_of_strands_names_match_the_pinned_strands(native):
    assert list(strands_adapter.CONTEXT_STRATEGY_PRESETS) == native["presets"]
    assert set(strands_adapter.VENDED_TOOLS) <= set(native["vended_tools"])
    classes = {"sliding_window": "SlidingWindowConversationManager", "summarizing": "SummarizingConversationManager"}
    for manager, cls in classes.items():
        assert set(strands_adapter.CONTEXT_MANAGERS[manager]) <= set(native["context_parameters"][cls])


@needs_venv
def test_the_vendored_reference_is_the_pinned_strands_source(native):
    package_dir = Path(native["package_dir"])
    vendored = {path.relative_to(REFERENCE_DIR / "strands").as_posix(): path
                for path in (REFERENCE_DIR / "strands").rglob("*") if path.is_file()}  # fmt: skip
    assert set(vendored) == set(reference_sources(package_dir)), "re-run hive/agents/strands/vendor_reference.py"
    differing = [relative for relative, path in vendored.items() if path.read_bytes() != (package_dir / relative).read_bytes()]
    assert differing == []


def test_the_reference_covers_the_api_an_extension_needs():
    for relative in ("hooks/events.py", "plugins/plugin.py", "tools/decorator.py", "agent/agent.py",
                     "agent/conversation_manager/summarizing_conversation_manager.py", "multiagent/swarm.py",
                     "multiagent/graph.py", "interventions/handler.py", "vended_tools/subagent/subagent.py",
                     "_context_manager/presets.py", "background_tasks/_types.py"):  # fmt: skip
        assert (REFERENCE_DIR / "strands" / relative).is_file(), relative


def test_the_reference_states_its_version_source_and_license():
    readme = (REFERENCE_DIR / "README.md").read_text()
    assert "strands-agents 1.61.1" in readme and "Apache-2.0" in readme
    notice = (REFERENCE_DIR / "NOTICE").read_text()
    assert "Apache License" in notice and "Version 2.0" in notice


def test_every_lock_is_rendered_for_valves_md():
    locks = [entry for entry in STRANDS_SURFACE.entries if entry.status == "lock"]
    rendered = STRANDS_SURFACE.render_locks()
    assert locks and all(f"`{entry.name}`" in rendered for entry in locks)


def test_the_model_retry_and_sandbox_are_locked_with_their_principles():
    status = {entry.name: (entry.status, entry.reason.split(":")[0]) for entry in STRANDS_SURFACE.entries}
    assert status["Agent.model"] == ("lock", "P3")
    assert status["Agent.aux_model"] == ("lock", "P3")
    assert status["Agent.retry_strategy"] == ("lock", "P12")
    assert status["Agent.sandbox"] == ("lock", "isolation")
    assert status["Agent.session_manager"] == ("lock", "isolation")
    assert status["Agent.__call__.limits"] == ("lock", "run")


def test_what_hive_exposes_says_where_a_candidate_sets_it():
    for name in ("Agent.conversation_manager", "Agent.context_manager", "Agent.tool_executor", "Agent.background_tasks",
                 "Agent.interventions", "vended_tools.notebook", "Agent.as_tool.preserve_context"):  # fmt: skip
        entry = next(entry for entry in STRANDS_SURFACE.entries if entry.name == name)
        assert entry.status == "expose" and entry.reason, name
