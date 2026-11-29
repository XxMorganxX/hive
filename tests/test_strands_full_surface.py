"""Layer 2 for the Strands adapter's full customization surface: the real runner in the real
Strands venv, offline, with the scripted provider (tasks/full-framework-surface.md, Strands).

What these pin:
- every Agent the trial process builds, not only the entry agent, gets HIVE's guards: the
  experiment's model, HIVE's retry and sandbox, the trace with its own label, a turn cap, and
  its messages saved (P3, P6, P12);
- the declarative valves ([valves.context], [valves.tool_execution], tool_descriptions/,
  the notebook tool) and roles (agents/<role>/, offered to the entry agent as tools);
- extension packages, and extension() returning several plugins and intervention handlers.

The scripted model is one script shared by every agent in the run: turns are consumed in the
order the agents ask for them. Skipped unless .venvs/strands is built.
"""

import json
from pathlib import Path

import pytest
from test_strands_runner import (
    STRANDS_PYTHON,
    run_in_strands_venv,
    run_script,
    text,
    tool,
    trace_lines,
    write_candidate,
)

pytestmark = pytest.mark.skipif(not STRANDS_PYTHON.exists(), reason="the Strands venv is not built (.venvs/strands)")


def extension_source(body: str, imports: str = "", name: str = "probe", plugin: str = "Probe") -> str:
    return f'''
from strands import Agent, tool
from strands.plugins import Plugin, hook
{imports}


class {plugin}(Plugin):
    name = "{name}"
{body}


def extension():
    return {plugin}()
'''


def model_call_agents(trace_dir: Path) -> list[str | None]:
    return [line.get("agent") for line in trace_lines(trace_dir, "model_call")]


def tool_results(trace_dir: Path) -> list[dict]:
    return trace_lines(trace_dir, "tool_result")


# --- every agent is guarded -----------------------------------------------------------------

ASK_CHILD = extension_source('''
    @tool
    def ask_child(self, question: str) -> str:
        """Ask a fresh sub-agent."""
        child = Agent(system_prompt="You answer questions.")
        return str(child(question))
''')


def test_a_sub_agent_built_without_a_model_gets_the_experiments_model_and_its_own_trace(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["ask_child"]\n',
                                files={"extensions/probe.py": ASK_CHILD})  # fmt: skip
    turns = [[tool("ask_child", question="6*7?")], [text("child says 42")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert model_call_agents(trace_dir) == ["main", "agent", "main"]
    assert "child says 42" in tool_results(trace_dir)[0]["content"]
    built = trace_lines(trace_dir, "agent_built")
    assert [(line["label"], line["parent"]) for line in built] == [("main", None), ("agent", "main")]
    child_messages = json.loads((trace_dir / "messages" / "agent.json").read_text())
    assert "child says 42" in json.dumps(child_messages)
    assert "child says 42" in json.dumps(json.loads((trace_dir / "messages.json").read_text()))


def test_every_agent_gets_its_own_label_and_messages_file(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["ask_child"]\n',
                                files={"extensions/probe.py": ASK_CHILD})  # fmt: skip
    turns = [[tool("ask_child", question="one")], [text("first")], [tool("ask_child", question="two")],
             [text("second")], [text("done")]]  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert model_call_agents(trace_dir) == ["main", "agent", "main", "agent-2", "main"]
    assert sorted(path.name for path in (trace_dir / "messages").iterdir()) == ["agent-2.json", "agent.json"]
    assert json.loads((trace_dir / "messages" / "agent-2.json").read_text())["parent"] == "main"


def test_every_trace_line_of_hives_hooks_names_its_agent(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["ask_child"]\n',
                                files={"extensions/probe.py": ASK_CHILD})  # fmt: skip
    turns = [[tool("ask_child", question="q")], [text("a")], [text("done")]]
    _, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    messages = trace_lines(trace_dir, "message")
    assert {line["agent"] for line in messages} == {"main", "agent"}


def test_a_sub_agent_given_another_model_object_is_model_mismatch(tmp_path):
    source = extension_source('''
    @tool(context=True)
    def ask_child(self, question: str, tool_context) -> str:
        """Ask a sub-agent on another model object."""
        other = type(tool_context.agent.model)()
        return str(Agent(model=other)(question))
''')
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["ask_child"]\n',
                                files={"extensions/probe.py": source})  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, [[tool("ask_child", question="q")], [text("done")]], candidate=candidate)
    assert result.error_class == "model_mismatch", result.error
    assert trace_lines(trace_dir, "model_guard")


def test_setting_aux_model_to_another_model_is_model_mismatch(tmp_path):
    source = extension_source('''
    def init_agent(self, agent):
        setattr(agent, "aux_" + "model", type(agent.model)())
''')
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/probe.py": source})
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.error_class == "model_mismatch", result.error


@pytest.mark.parametrize("argument, needle", [
    ("session_manager=object()", "session_manager"),
    ("memory_manager=object()", "memory_manager"),
    ("load_tools_from_directory=True", "load_tools_from_directory"),
    ("retry_strategy=__import__('strands').ModelRetryStrategy(max_attempts=9)", "retry_strategy"),
], ids=["session_manager", "memory_manager", "tool_directory", "own_retry"])  # fmt: skip
def test_a_sub_agent_asking_for_a_locked_option_is_refused_at_load(tmp_path, argument, needle):
    source = extension_source(f'''
    def init_agent(self, agent):
        Agent({argument})
''')
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/probe.py": source})
    result, _, trace_dir = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.error_class == "harness_load_error", result.error
    assert needle in result.load_report.extensions[0].error
    assert trace_lines(trace_dir, "agent_refused")


def test_a_sub_agent_gets_hives_retry_sandbox_and_quiet_callback(tmp_path):
    source = extension_source('''
    @tool
    def inspect_child(self) -> str:
        """Describe a fresh sub-agent."""
        child = Agent()
        return " ".join([type(child._retry_strategy).__name__, type(child.sandbox).__name__,
                         getattr(child.callback_handler, "__name__", "?")])
''')
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["inspect_child"]\n',
                                files={"extensions/probe.py": source})  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, [[tool("inspect_child")], [text("done")]], candidate=candidate)
    assert result.status == "completed", result.error
    assert tool_results(trace_dir)[0]["content"].count("HiveRetry PgidRecordingSandbox null_callback_handler") == 1


def test_a_sub_agent_invoked_without_limits_stops_at_the_experiments_turn_cap(tmp_path):
    source = extension_source('''
    @tool
    def ask_child(self, question: str) -> str:
        """Ask a sub-agent that never stops on its own."""
        return str(Agent(tools=[__import__("strands.vended_tools", fromlist=["shell"]).shell])(question))
''')
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["ask_child"]\n',
                                files={"extensions/probe.py": source})  # fmt: skip
    looping = [tool("shell", command="true")]
    turns = [[tool("ask_child", question="q")], looping, looping, looping, [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate, max_turns=3)
    assert result.status == "completed", result.error
    assert [line["agent"] for line in trace_lines(trace_dir, "turn_cap")] == ["agent"]
    assert "max_turns=3" in tool_results(trace_dir)[-1]["content"]


def test_a_graph_built_inside_an_extension_runs_every_node_guarded(tmp_path):
    source = extension_source('''
    @tool
    async def run_graph(self, task: str) -> str:
        """Plan, then write."""
        builder = GraphBuilder()
        builder.add_node(Agent(name="planner", system_prompt="Plan."), "planner")
        builder.add_node(Agent(name="writer", system_prompt="Write."), "writer")
        builder.add_edge("planner", "writer")
        builder.set_entry_point("planner")
        result = await builder.build().invoke_async(task)
        return str(result.results["writer"].result)
''', imports="from strands.multiagent import GraphBuilder")
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["run_graph"]\n',
                                files={"extensions/probe.py": source})  # fmt: skip
    turns = [[tool("run_graph", task="t")], [text("PLAN")], [text("WRITTEN")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert model_call_agents(trace_dir) == ["main", "planner", "writer", "main"]
    assert (trace_dir / "messages" / "planner.json").is_file() and (trace_dir / "messages" / "writer.json").is_file()


# --- tracing -----------------------------------------------------------------------------------


def test_structured_output_parse_calls_are_recorded_with_their_agent(tmp_path):
    probe = run_in_strands_venv(tmp_path, f"""
import asyncio
from pathlib import Path
from types import SimpleNamespace as NS

class Parse:
    async def parse(self, **request):
        return NS(model="gpt-5-nano-2025-08-07", usage=NS(prompt_tokens=50, completion_tokens=5,
                  prompt_tokens_details=NS(cached_tokens=10)))

raw = NS(chat=NS(completions=None), beta=NS(chat=NS(completions=Parse())))
trace = runner.Trace(Path({str(tmp_path / 't.jsonl')!r}))
client = runner.RecordingOpenAIClient(raw, trace)
runner.CURRENT_AGENT.set("judge")
asyncio.run(client.beta.chat.completions.parse(model="gpt-5-nano", messages=[]))
print(Path({str(tmp_path / 't.jsonl')!r}).read_text().strip())
""")
    assert probe["type"] == "model_call" and probe["agent"] == "judge"
    assert probe["model"] == "gpt-5-nano-2025-08-07" and probe["usage"]["input_tokens"] == 40


# --- [valves.context] ----------------------------------------------------------------------------


def context_candidate(tmp_path: Path, body: str, files: dict | None = None):
    return write_candidate(tmp_path / "candidate", valves=f"\n[valves.context]\n{body}", files=files)


@pytest.mark.parametrize("body, conversation_manager, context_manager", [
    ('manager = "sliding_window"\nwindow_size = 6\nper_turn = 2\npin_first = 1\nproactive_compression = 0.5\n',
     "SlidingWindowConversationManager", False),
    ('manager = "summarizing"\nsummary_ratio = 0.5\npreserve_recent_messages = 2\n',
     "SummarizingConversationManager", False),
    ('manager = "null"\n', "NullConversationManager", False),
    ('manager = "auto"\n', "NullConversationManager", True),
    ('manager = "agentic"\n', "NullConversationManager", True),
    ('manager = "pipeline"\nstrategies = ["large_tool_offloading", "overflow_protection"]\nstash = false\n',
     "NullConversationManager", True),
], ids=["sliding_window", "summarizing", "null", "auto", "agentic", "pipeline"])  # fmt: skip
def test_every_context_manager_kind_runs_offline(tmp_path, body, conversation_manager, context_manager):
    result, _, trace_dir = run_script(tmp_path, [[tool("shell", command="true")], [text("done")]],
                                      candidate=context_candidate(tmp_path, body))  # fmt: skip
    assert result.status == "completed", result.error
    agent = trace_lines(trace_dir, "harness")[0]["agents"]["main"]
    assert (agent["conversation_manager"], agent["context_manager"]) == (conversation_manager, context_manager)


def test_context_parameters_reach_the_conversation_manager(tmp_path):
    probe = run_in_strands_venv(tmp_path, """
kwargs = runner.context_arguments({"manager": "sliding_window", "window_size": 6, "per_turn": 2,
                                   "should_truncate_results": False, "pin_first": 1, "proactive_compression": 0.5})
manager = kwargs["conversation_manager"]
summarizing = runner.context_arguments({"manager": "summarizing", "summary_ratio": 0.5, "preserve_recent_messages": 2,
                                        "summarization_system_prompt": "Be brief."})["conversation_manager"]
pipeline = runner.context_arguments({"manager": "pipeline", "strategies": ["stale_tool_cleanup"], "stash": False})
print(json.dumps({"window": manager.window_size, "per_turn": manager.per_turn, "truncate": manager.should_truncate_results,
                  "pin": manager.pin_first, "threshold": manager._compression_threshold,
                  "ratio": summarizing.summary_ratio, "recent": summarizing.preserve_recent_messages,
                  "prompt": summarizing.summarization_system_prompt, "pipeline": pipeline["context_manager"]}))
""")
    assert probe == {"window": 6, "per_turn": 2, "truncate": False, "pin": 1, "threshold": 0.5, "ratio": 0.5,
                     "recent": 2, "prompt": "Be brief.",
                     "pipeline": {"strategies": ["stale_tool_cleanup"], "stash": False}}  # fmt: skip


def test_a_summarizing_manager_summarizes_with_the_experiments_model_on_overflow(tmp_path):
    candidate = context_candidate(tmp_path, 'manager = "summarizing"\nsummary_ratio = 0.5\npreserve_recent_messages = 1\n')
    turns = [[tool("shell", command="true")], [tool("shell", command="true")],
             {"error": {"kind": "context_overflow", "message": "too long"}}, [text("SUMMARY")], [text("done")]]  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert "SUMMARY" in (trace_dir / "messages.json").read_text()
    assert len(trace_lines(trace_dir, "model_call")) == 4  # the summary call is traced and labelled
    assert set(model_call_agents(trace_dir)) == {"main"}


# --- [valves.tool_execution] ---------------------------------------------------------------------


def test_a_sequential_executor_runs_a_batch_in_order(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='\n[valves.tool_execution]\nexecutor = "sequential"\n')
    turns = [[tool("shell", command="sleep 0.3; echo first >> order.txt"), tool("shell", command="echo second >> order.txt")],
             [text("done")]]  # fmt: skip
    result, workdir, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert (workdir / "order.txt").read_text().split() == ["first", "second"]
    assert trace_lines(trace_dir, "harness")[0]["agents"]["main"]["tool_executor"] == "SequentialToolExecutor"


def test_background_tasks_run_a_tool_and_the_run_waits_for_it(tmp_path):
    valves = '\n[valves.tool_execution.background]\nalways = ["shell"]\nmax_concurrency = 2\ntimeout_s = 20\n'
    candidate = write_candidate(tmp_path / "candidate", valves=valves)
    turns = [[tool("shell", command="sleep 0.3; echo hi > bg.txt")], [text("waiting")], [text("done")]]
    result, workdir, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert (workdir / "bg.txt").read_text().strip() == "hi"
    assert trace_lines(trace_dir, "harness")[0]["agents"]["main"]["background_tasks"] is True


def test_background_tasks_naming_an_unknown_tool_is_harness_load_error(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='\n[valves.tool_execution.background]\nnever = ["nope"]\n')
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.error_class == "harness_load_error"
    assert "nope" in result.error


# --- vended tools --------------------------------------------------------------------------------

DESCRIPTION_PROBE = extension_source('''
    @hook
    def record(self, event: BeforeModelCallEvent) -> None:
        Path("shell-description.txt").write_text(event.agent.tool_registry.registry["shell"].tool_spec["description"])
''', imports="from pathlib import Path\nfrom strands.hooks import BeforeModelCallEvent")


def test_a_tool_description_override_is_what_the_model_is_offered(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/probe.py": DESCRIPTION_PROBE,
                                                               "tool_descriptions/shell.md": "Run ONE command.\n"})  # fmt: skip
    result, workdir, _ = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.status == "completed", result.error
    assert (workdir / "shell-description.txt").read_text() == "Run ONE command."


def test_the_notebook_tool_keeps_notes_for_the_run(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["notebook"]\n')
    # tool() takes the tool's name positionally, so the notebook's own `name` goes in by hand.
    turns = [[{"tool": "notebook", "input": {"mode": "create", "name": "plan", "new_str": "step one"}}],
             [{"tool": "notebook", "input": {"mode": "read", "name": "plan"}}], [text("done")]]  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    results = tool_results(trace_dir)
    assert [line["status"] for line in results] == ["success", "success"]
    assert "step one" in results[1]["content"]


# --- declarative roles -----------------------------------------------------------------------------

REVIEWER = {"agents/reviewer/SYSTEM.md": "You review code.",
            "agents/reviewer/agent.toml": 'description = "Reviews code."\ntools = ["shell"]\n'}  # fmt: skip


def test_a_role_is_a_tool_of_the_entry_agent_with_its_own_label_and_messages(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files=REVIEWER)
    turns = [[tool("reviewer", input="check this")], [text("LGTM")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert model_call_agents(trace_dir) == ["main", "reviewer", "main"]
    assert "LGTM" in tool_results(trace_dir)[0]["content"]
    harness = trace_lines(trace_dir, "harness")[0]
    assert "reviewer" in harness["tools"] and harness["agents"]["reviewer"]["tools"] == ["shell"]
    assert "LGTM" in (trace_dir / "messages" / "reviewer.json").read_text()


def test_a_role_is_offered_only_its_own_tools(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files=REVIEWER)
    turns = [[tool("reviewer", input="x")], [tool("file_editor", command="view", path="/")], [text("no editor")],
             [text("done")]]  # fmt: skip
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    editor = [line for line in tool_results(trace_dir) if line["name"] == "file_editor"]
    assert editor[0]["status"] == "error" and editor[0]["agent"] == "reviewer"


def test_a_role_may_use_an_extension_tool_the_entry_agent_is_not_offered(tmp_path):
    counter = extension_source('''
    @tool
    def word_count(self, text: str) -> int:
        """Count words."""
        return len(text.split())
''')
    files = {"extensions/probe.py": counter, "agents/counter/SYSTEM.md": "You count.",
             "agents/counter/agent.toml": 'tools = ["word_count"]\n'}  # fmt: skip
    candidate = write_candidate(tmp_path / "candidate", files=files)
    turns = [[tool("counter", input="a b c")], [tool("word_count", text="a b c")], [text("3")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert "word_count" not in trace_lines(trace_dir, "harness")[0]["tools"]
    counted = next(line for line in tool_results(trace_dir) if line["name"] == "word_count")
    assert (counted["status"], counted["agent"]) == ("success", "counter")


def test_a_role_listing_a_tool_nobody_provides_is_harness_load_error(tmp_path):
    files = {"agents/reviewer/SYSTEM.md": "x", "agents/reviewer/agent.toml": 'tools = ["telepathy"]\n'}
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=write_candidate(tmp_path / "candidate", files=files))
    assert result.error_class == "harness_load_error"
    assert "telepathy" in result.error and "reviewer" in result.error


def test_a_role_named_like_an_extension_tool_is_harness_load_error(tmp_path):
    counter = extension_source('''
    @tool
    def reviewer(self, text: str) -> str:
        """Clashes with the role."""
        return text
''')
    files = {**REVIEWER, "extensions/probe.py": counter}
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=write_candidate(tmp_path / "candidate", files=files))
    assert result.error_class == "harness_load_error"
    assert "reviewer" in result.error


# --- extension packages and entry points --------------------------------------------------------------

PACKAGE_INIT = '''
import json
from pathlib import Path

from strands.hooks import BeforeToolCallEvent
from strands.plugins import Plugin, hook

from .rules import blocked


class Policy(Plugin):
    name = "policy"

    @hook
    def block(self, event: BeforeToolCallEvent) -> None:
        if blocked(str(event.tool_use["input"].get("command", ""))):
            event.cancel_tool = "blocked by policy"


def extension():
    return Policy()
'''
PACKAGE_RULES = '''
import json
from pathlib import Path

WORDS = json.loads((Path(__file__).parent / "data" / "words.json").read_text())


def blocked(command):
    if "explode" in command:
        raise ValueError("rules exploded")
    return any(word in command for word in WORDS)
'''


def package_files(name: str = "policy") -> dict[str, str]:
    return {f"extensions/{name}/__init__.py": PACKAGE_INIT.replace('"policy"', f'"{name}"'),
            f"extensions/{name}/rules.py": PACKAGE_RULES, f"extensions/{name}/data/words.json": '["rm "]'}  # fmt: skip


def test_an_extension_package_loads_its_helpers_and_data_and_is_reported_by_directory(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files=package_files())
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "keep.txt").write_text("x")
    turns = [[tool("shell", command="rm keep.txt")], [text("done")]]
    result, workdir, _ = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    load = result.load_report.extensions[0]
    assert (load.path, load.loaded, load.registered) == ("extensions/policy", True, ("before_tool_call",))
    assert (workdir / "keep.txt").exists()


def test_a_throw_in_a_package_helper_is_attributed_to_the_package(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files=package_files())
    result, _, _ = run_script(tmp_path, [[tool("shell", command="explode")], [text("done")]], candidate=candidate)
    assert result.error_class == "extension_error", result.error
    assert any("extensions/policy" in error and "rules exploded" in error for error in result.load_report.runtime_errors)


def test_a_package_named_like_a_stdlib_module_never_shadows_it(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files=package_files("json"))
    result, _, _ = run_script(tmp_path, [[tool("shell", command="true")], [text("done")]], candidate=candidate)
    assert result.status == "completed", result.error
    assert result.load_report.extensions[0].path == "extensions/json"


MULTI_ENTRY = '''
from strands.interventions import Deny, InterventionHandler, Proceed
from strands.plugins import Plugin


class Quiet(Plugin):
    name = "guard"


class NoRm(InterventionHandler):
    name = "guard:no-rm"

    def before_tool_call(self, event, **kwargs):
        if "rm " in str(event.tool_use["input"].get("command", "")):
            return Deny(reason="rm is denied")
        return Proceed()


def extension():
    return [Quiet(), NoRm()]
'''


def test_extension_may_return_plugins_and_intervention_handlers(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/guard.py": MULTI_ENTRY})
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "keep.txt").write_text("x")
    result, workdir, trace_dir = run_script(tmp_path, [[tool("shell", command="rm keep.txt")], [text("done")]],
                                            candidate=candidate)  # fmt: skip
    assert result.status == "completed", result.error
    assert (workdir / "keep.txt").exists()
    assert "rm is denied" in tool_results(trace_dir)[0]["content"]
    load = result.load_report.extensions[0]
    assert (load.path, load.loaded, load.registered) == ("extensions/guard.py", True, ("before_tool_call",))


def test_an_item_not_named_after_its_extension_is_harness_load_error(tmp_path):
    source = MULTI_ENTRY.replace('name = "guard:no-rm"', 'name = "no-rm"')
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/guard.py": source})
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.error_class == "harness_load_error"
    assert "guard:" in result.load_report.extensions[0].error


def test_an_empty_list_from_extension_is_harness_load_error(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", files={"extensions/guard.py": "def extension():\n    return []\n"})
    result, _, _ = run_script(tmp_path, [[text("done")]], candidate=candidate)
    assert result.error_class == "harness_load_error"


SUBAGENT_TOOL = '''
from strands.plugins import Plugin
from strands.vended_tools import make_subagent


class Delegate(Plugin):
    name = "delegate"

    def init_agent(self, agent):
        agent.tool_registry.register_tool(make_subagent())


def extension():
    return Delegate()
'''


def test_the_sdks_subagent_tool_added_by_an_extension_builds_guarded_children(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["subagent"]\n',
                                files={"extensions/delegate.py": SUBAGENT_TOOL})  # fmt: skip
    turns = [[tool("subagent", task="Say hi.")], [text("hi from the child")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert result.load_report.extensions[0].registered == ("register_tool", "tool:subagent")
    labels = model_call_agents(trace_dir)
    assert labels[0] == "main" and labels[-1] == "main" and labels[1] not in (None, "main")
    assert "hi from the child" in tool_results(trace_dir)[0]["content"]


# --- the extension guide's examples run as written --------------------------------------------

API_GUIDE = Path(__file__).resolve().parents[1] / "hive" / "agents" / "strands" / "EXTENSIONS_API.md"


def guide_example(heading: str) -> str:
    section = API_GUIDE.read_text().split(heading, 1)[1]
    return section.split("```python\n", 1)[1].split("```", 1)[0]


def test_the_guides_package_example_loads_and_denies(tmp_path):
    files = {"extensions/policy/__init__.py": guide_example("### Packages and several items per extension"),
             "extensions/policy/rules.py": "def is_blocked(command, blocked):\n    return any(w in command for w in blocked)\n",
             "extensions/policy/blocked.txt": "rm\n"}  # fmt: skip
    candidate = write_candidate(tmp_path / "candidate", files=files)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "keep.txt").write_text("x")
    result, workdir, _ = run_script(tmp_path, [[tool("shell", command="rm keep.txt")], [text("done")]], candidate=candidate)
    assert result.status == "completed", result.error
    assert (workdir / "keep.txt").exists()


def test_the_guides_sub_agent_example_runs_a_guarded_reviewer(tmp_path):
    candidate = write_candidate(tmp_path / "candidate", valves='tools = ["second_opinion"]\n', files={
        "extensions/second_opinion.py": guide_example("### Building agents: sub-agents, Swarm, Graph")})  # fmt: skip
    turns = [[tool("second_opinion", question="2+2?")], [text("4")], [text("done")]]
    result, _, trace_dir = run_script(tmp_path, turns, candidate=candidate)
    assert result.status == "completed", result.error
    assert model_call_agents(trace_dir) == ["main", "reviewer", "main"]


def test_a_delegating_roles_reply_is_the_runs_final_answer(tmp_path):
    files = {"agents/solver/SYSTEM.md": "You solve it.", "agents/solver/agent.toml": "delegate = true\n"}
    candidate = write_candidate(tmp_path / "candidate", files=files)
    result, _, trace_dir = run_script(tmp_path, [[tool("solver", input="6*7")], [text("ANSWER: 42")]], candidate=candidate)
    assert result.status == "completed", result.error
    assert result.final_text == "ANSWER: 42"
    assert model_call_agents(trace_dir) == ["main", "solver"]  # no further call by the entry agent
