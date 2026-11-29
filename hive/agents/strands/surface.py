"""Every native option of strands-agents 1.61.1, classified for HIVE (hive/agents/surface.py).

expose: where a candidate sets it (a valve, a candidate file, or an extension). lock: the
principle that requires it, enforced by the adapter or the runner. irrelevant: why it can't
change a headless trial's outcome. tests/test_strands_surface.py enumerates the installed SDK
and fails on any option missing here; VALVES.md's "Not editable" section is `render_locks()`.
"""

from __future__ import annotations

from hive.agents.surface import Surface, SurfaceEntry

EXTENSION = "an extension (the agents it builds get HIVE's guards)"
CONTEXT_VALVE = "[valves.context] {} (or a role's [context])"
HOOK = "an extension hook (@hook, agent.add_hook)"
MULTI_AGENT = "an extension, inside a tool or hook; every node agent gets HIVE's guards"


def _expose(name: str, where: str) -> SurfaceEntry:
    return SurfaceEntry(name, "expose", where)


def _lock(name: str, reason: str) -> SurfaceEntry:
    return SurfaceEntry(name, "lock", reason)


def _irrelevant(name: str, why: str) -> SurfaceEntry:
    return SurfaceEntry(name, "irrelevant", why)


_AGENT = (
    _lock("Agent.model", "P3: every agent uses the experiment's model object; another model object or a model id "
                         "is model_mismatch"),
    _expose("Agent.messages", f"{EXTENSION}, or BeforeInvocationEvent.messages; priming messages as a candidate "
                              "file are deferred"),
    _expose("Agent.tools", "the tools valve, a role's tools, an extension's @tool"),
    _expose("Agent.system_prompt", "SYSTEM.md, agents/<role>/SYSTEM.md"),
    _expose("Agent.structured_output_model", f"{EXTENSION}; a declarative valve is deferred"),
    _irrelevant("Agent.callback_handler", "prints the stream to a console; trials are headless (HIVE passes None)"),
    _expose("Agent.conversation_manager", CONTEXT_VALVE.format("manager = sliding_window | summarizing | null")),
    _expose("Agent.record_direct_tool_call", EXTENSION),
    _lock("Agent.load_tools_from_directory", "isolation: it would import and hot-reload code from the task's "
                                             "working directory"),
    _irrelevant("Agent.trace_attributes", "OpenTelemetry span attributes; telemetry is off in trials"),
    _irrelevant("Agent.baggage_attributes", "OpenTelemetry baggage; telemetry is off in trials"),
    _lock("Agent.aux_model", "P3: side calls (summaries, judges, steering) use the experiment's model; any other "
                             "aux_model is model_mismatch"),
    _expose("Agent.agent_id", EXTENSION),
    _expose("Agent.name", "a role's directory name (agents/<role>/), or an extension"),
    _expose("Agent.description", "agents/<role>/agent.toml description, or an extension"),
    _expose("Agent.state", f"{EXTENSION} (agent.state)"),
    _expose("Agent.context_manager", CONTEXT_VALVE.format("manager = auto | agentic | pipeline")),
    _expose("Agent.plugins", "extensions/ (extension() returns Plugins)"),
    _expose("Agent.hooks", HOOK),
    _expose("Agent.interventions", "extensions/ (extension() returns InterventionHandlers)"),
    _lock("Agent.session_manager", "isolation: it persists the conversation outside the trial (P7)"),
    _lock("Agent.memory_manager", "isolation: memories outlive the trial, and extraction makes model calls of its "
                                  "own (P12)"),
    _expose("Agent.structured_output_prompt", f"{EXTENSION}; a declarative valve is deferred"),
    _expose("Agent.tool_executor", "[valves.tool_execution] executor"),
    _lock("Agent.retry_strategy", "P12: every retry is a billed call; HIVE's retry (the experiment's "
                                  "max_model_attempts) is the only one, or None for none"),
    _irrelevant("Agent.concurrent_invocation_mode", "guards one agent object against concurrent invocations; it "
                                                    "changes no single run"),
    _irrelevant("Agent.checkpointing", "pauses the loop for an outside resumer (stop_reason 'checkpoint'); a trial "
                                       "has none, so it can only end the run unanswered"),
    _lock("Agent.sandbox", "isolation: commands run in HIVE's host sandbox, which records every shell so a timeout "
                           "can stop it"),
    _lock("Agent.storage", "isolation: it persists agent state outside the trial"),
    _expose("Agent.background_tasks", "[valves.tool_execution.background]"),
)

_INVOCATION = (
    _lock("Agent.__call__.prompt", "run: the task's instruction is the suite's"),
    _expose("Agent.__call__.invocation_state", EXTENSION),
    _expose("Agent.__call__.structured_output_model", f"{EXTENSION}; a declarative valve is deferred"),
    _expose("Agent.__call__.structured_output_prompt", f"{EXTENSION}; a declarative valve is deferred"),
    _irrelevant("Agent.__call__.idempotency_token", "deduplicates resumed invocations across processes"),
    _lock("Agent.__call__.limits", "run: the entry agent's turn limit is the experiment's max_turns (every other "
                                   "agent is capped at it too)"),
    _expose("Agent.__call__.cancel_signal", EXTENSION),
    _expose("Agent.as_tool.name", "a role's directory name (agents/<role>/)"),
    _expose("Agent.as_tool.description", "agents/<role>/agent.toml description"),
    _expose("Agent.as_tool.preserve_context", "agents/<role>/agent.toml preserve_context"),
    _expose("Agent.as_tool.delegate", "agents/<role>/agent.toml delegate"),
)

_CONTEXT = (
    _expose("ConversationManager", "a subclass in an extension (agent.conversation_manager in init_agent)"),
    _expose("ConversationManager.proactive_compression", CONTEXT_VALVE.format("proactive_compression")),
    _expose("NullConversationManager", CONTEXT_VALVE.format('manager = "null"')),
    _irrelevant("NullConversationManager.proactive_compression", "a null manager reduces nothing, so a compression "
                                                                 "threshold has nothing to trigger"),
    _expose("SlidingWindowConversationManager", CONTEXT_VALVE.format('manager = "sliding_window"')),
    *(_expose(f"SlidingWindowConversationManager.{key}", CONTEXT_VALVE.format(key))
      for key in ("window_size", "should_truncate_results", "per_turn", "pin_first", "proactive_compression")),
    _expose("SummarizingConversationManager", CONTEXT_VALVE.format('manager = "summarizing"')),
    *(_expose(f"SummarizingConversationManager.{key}", CONTEXT_VALVE.format(key))
      for key in ("summary_ratio", "preserve_recent_messages", "summarization_system_prompt", "pin_first",
                  "proactive_compression")),
    _expose("SummarizingConversationManager.summarization_agent", EXTENSION),
    _expose("context_manager:auto", CONTEXT_VALVE.format('manager = "auto"')),
    _expose("context_manager:agentic", CONTEXT_VALVE.format('manager = "agentic"')),
    _expose("ContextManager.strategies", CONTEXT_VALVE.format('manager = "pipeline", strategies') +
            "; raw Offload strategies through an extension"),
    _expose("ContextManager.stash", CONTEXT_VALVE.format("stash")),
    *(_expose(f"context_strategy:{name}", CONTEXT_VALVE.format("strategies"))
      for name in ("proactive_summarization", "large_tool_offloading", "overflow_protection", "stale_tool_cleanup")),
)

_TOOL_EXECUTION = (
    _lock("BackgroundTasksConfig.wait_for_completion", "run: a run must not end while its tools still run"),
    *(_expose(f"BackgroundTasksConfig.{key}", f"[valves.tool_execution.background] {key}")
      for key in ("agentic", "always", "never", "max_concurrency")),
    _expose("BackgroundTasksConfig.timeout", "[valves.tool_execution.background] timeout_s (capped at the trial's "
                                             "time limit)"),
    _expose("tools.executors.ConcurrentToolExecutor", '[valves.tool_execution] executor = "concurrent"'),
    _expose("tools.executors.SequentialToolExecutor", '[valves.tool_execution] executor = "sequential"'),
)

_EVENTS = (
    *(_expose(f"event:{name}", HOOK)
      for name in ("AgentInitializedEvent", "BeforeInvocationEvent", "AfterInvocationEvent", "MessageAddedEvent",
                   "MessageUpdatedEvent", "BeforeToolsEvent", "AfterToolsEvent", "BeforeToolCallEvent",
                   "AfterToolCallEvent", "BeforeModelCallEvent", "AfterModelCallEvent")),
    *(_expose(f"event:{name}", "a MultiAgentPlugin on a Swarm or Graph that an extension builds")
      for name in ("MultiAgentInitializedEvent", "BeforeNodeCallEvent", "AfterNodeCallEvent",
                   "BeforeMultiAgentInvocationEvent", "AfterMultiAgentInvocationEvent")),
)

_VENDED = (
    _lock("vended_tools.a2a_client", "isolation: it talks to remote agents, whose models are outside the gateway "
                                     "(P3); validate rejects importing it"),
    _expose("vended_tools.file_editor", "the tools valve; tool_descriptions/file_editor.md"),
    _irrelevant("vended_tools.handoff_to_user", "it interrupts for a human; a headless trial has none, so the run "
                                                "ends unanswered"),
    _lock("vended_tools.http_request", "isolation: network access is the experiment's policy, not the harness's; "
                                       "validate rejects importing it"),
    _lock("vended_tools.mcp_router", "isolation: it starts tool servers outside the trial's process; validate "
                                     "rejects importing it or strands.tools.mcp"),
    _expose("vended_tools.notebook", "the tools valve; tool_descriptions/notebook.md"),
    _expose("vended_tools.python_repl", "the tools valve; tool_descriptions/python_repl.md"),
    _expose("vended_tools.shell", "the tools valve; tool_descriptions/shell.md"),
    _irrelevant("vended_tools.sleep", "it only pauses; the shell can sleep too"),
    _expose("vended_tools.subagent", f"{EXTENSION} (make_subagent)"),
    _lock("vended_tools.web_fetch", "isolation: it fetches from the network, and validate rejects importing it "
                                    "(its 'web-fetch' extra is not installed anyway)"),
    _expose("vended_plugins.context_injector", EXTENSION),
    _expose("vended_plugins.context_offloader", EXTENSION),
    _expose("vended_plugins.goal", f"{EXTENSION}; its judge is a guarded agent on the experiment's model"),
    _expose("vended_plugins.skills", "skills/<name>/SKILL.md"),
    _expose("vended_plugins.steering", f"{EXTENSION}; its steering agent is guarded"),
    _expose("vended_interventions.cedar", "extensions/ (an InterventionHandler)"),
    _irrelevant("vended_interventions.hitl", "it asks a human to approve; a headless trial has none"),
)

_MULTI_AGENT = tuple(
    _expose(f"multiagent.{name}", MULTI_AGENT)
    for name in ("AgentSpec", "Choice", "EdgeCondition", "EdgeConditionWithContext", "Fixed", "GraphBuilder",
                 "GraphResult", "Inherit", "MultiAgentBase", "MultiAgentResult", "Open", "Option", "Preset", "Status",
                 "Swarm", "SwarmResult")
)

STRANDS_SURFACE = Surface((*_AGENT, *_INVOCATION, *_CONTEXT, *_TOOL_EXECUTION, *_EVENTS, *_VENDED, *_MULTI_AGENT))
