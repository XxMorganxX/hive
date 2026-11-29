# strands-agents reference (vendored, read-only)

strands-agents 1.61.1's own Python source for the API an extension uses, copied verbatim from
the installed package (`.venvs/strands/lib/python3.12/site-packages/strands/`) by
`hive/agents/strands/vendor_reference.py`. HIVE pins Strands at this version; write extensions
against these files. Licensed Apache-2.0 (see NOTICE).

Start with `strands/agent/agent.py` (`Agent.__init__` and `as_tool`), `strands/hooks/events.py`
(every event and the fields a hook may write), `strands/plugins/plugin.py` and
`strands/interventions/handler.py`. HIVE's extension guide says what HIVE adds or locks: every
`Agent` gets the experiment's model, HIVE's retry and sandbox, and HIVE's trace hooks.

Files:

- `strands/__init__.py`
- `strands/_context_manager/__init__.py`
- `strands/_context_manager/context_manager.py`
- `strands/_context_manager/presets.py`
- `strands/_context_manager/strategies/__init__.py`
- `strands/_context_manager/strategies/offload/__init__.py`
- `strands/_context_manager/strategies/offload/base.py`
- `strands/_context_manager/strategies/offload/drop.py`
- `strands/_context_manager/strategies/offload/summarize.py`
- `strands/_context_manager/strategies/offload/truncate.py`
- `strands/_context_manager/types.py`
- `strands/agent/__init__.py`
- `strands/agent/_agent_as_tool.py`
- `strands/agent/agent.py`
- `strands/agent/agent_result.py`
- `strands/agent/conversation_manager/__init__.py`
- `strands/agent/conversation_manager/conversation_manager.py`
- `strands/agent/conversation_manager/null_conversation_manager.py`
- `strands/agent/conversation_manager/sliding_window_conversation_manager.py`
- `strands/agent/conversation_manager/summarizing_conversation_manager.py`
- `strands/agent/state.py`
- `strands/background_tasks/__init__.py`
- `strands/background_tasks/_types.py`
- `strands/experimental/context_manager/__init__.py`
- `strands/hooks/__init__.py`
- `strands/hooks/events.py`
- `strands/hooks/registry.py`
- `strands/interventions/__init__.py`
- `strands/interventions/actions.py`
- `strands/interventions/handler.py`
- `strands/multiagent/__init__.py`
- `strands/multiagent/base.py`
- `strands/multiagent/graph.py`
- `strands/multiagent/spec.py`
- `strands/multiagent/swarm.py`
- `strands/plugins/__init__.py`
- `strands/plugins/decorator.py`
- `strands/plugins/multiagent_plugin.py`
- `strands/plugins/plugin.py`
- `strands/plugins/registry.py`
- `strands/tools/__init__.py`
- `strands/tools/decorator.py`
- `strands/tools/executors/__init__.py`
- `strands/tools/executors/concurrent.py`
- `strands/tools/executors/sequential.py`
- `strands/tools/tool_provider.py`
- `strands/types/agent.py`
- `strands/types/content.py`
- `strands/types/event_loop.py`
- `strands/types/exceptions.py`
- `strands/types/tools.py`
- `strands/vended_interventions/cedar/__init__.py`
- `strands/vended_interventions/cedar/_file_loaders.py`
- `strands/vended_interventions/cedar/_schema_generator.py`
- `strands/vended_interventions/cedar/cedar_authorization.py`
- `strands/vended_plugins/__init__.py`
- `strands/vended_plugins/context_injector/__init__.py`
- `strands/vended_plugins/context_injector/plugin.py`
- `strands/vended_plugins/context_offloader/__init__.py`
- `strands/vended_plugins/context_offloader/plugin.py`
- `strands/vended_plugins/context_offloader/search.py`
- `strands/vended_plugins/context_offloader/storage.py`
- `strands/vended_plugins/goal/__init__.py`
- `strands/vended_plugins/goal/judge.py`
- `strands/vended_plugins/goal/plugin.py`
- `strands/vended_plugins/skills/__init__.py`
- `strands/vended_plugins/skills/agent_skills.py`
- `strands/vended_plugins/skills/skill.py`
- `strands/vended_plugins/steering/__init__.py`
- `strands/vended_plugins/steering/context_providers/__init__.py`
- `strands/vended_plugins/steering/context_providers/ledger_provider.py`
- `strands/vended_plugins/steering/core/__init__.py`
- `strands/vended_plugins/steering/core/action.py`
- `strands/vended_plugins/steering/core/context.py`
- `strands/vended_plugins/steering/core/handler.py`
- `strands/vended_plugins/steering/handlers/__init__.py`
- `strands/vended_plugins/steering/handlers/llm/__init__.py`
- `strands/vended_plugins/steering/handlers/llm/llm_handler.py`
- `strands/vended_plugins/steering/handlers/llm/mappers.py`
- `strands/vended_tools/__init__.py`
- `strands/vended_tools/file_editor/__init__.py`
- `strands/vended_tools/file_editor/file_editor.py`
- `strands/vended_tools/notebook/__init__.py`
- `strands/vended_tools/notebook/notebook.py`
- `strands/vended_tools/notebook/types.py`
- `strands/vended_tools/python_repl/__init__.py`
- `strands/vended_tools/python_repl/python_repl.py`
- `strands/vended_tools/python_repl/types.py`
- `strands/vended_tools/shell/__init__.py`
- `strands/vended_tools/shell/shell.py`
- `strands/vended_tools/shell/types.py`
- `strands/vended_tools/subagent/__init__.py`
- `strands/vended_tools/subagent/subagent.py`
- `strands/vended_tools/subagent/types.py`
