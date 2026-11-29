"""Every native option of deepagents 0.7.28 that shapes a run, and what a candidate may do with it.

The rule (tasks/full-framework-surface.md): anything harness-shaped is a valve; a lock names the
principle that requires it (P3 the model, P12 spend, isolation, or the experiment's run
settings). `expose` entries say where a candidate sets the option. The rows cover the parameters
of `create_deep_agent`, of each built-in middleware and backend the runner builds, the keys of
each subagent spec, and the harness profile's fields. tests/test_deepagents_surface.py asks the
pinned venv for the same list, so a version bump can't add an option nobody has classified, and
VALVES.md must carry `render_locks()`.
"""

from __future__ import annotations

from hive.agents.surface import Surface, SurfaceEntry


def _expose(name: str, where: str) -> SurfaceEntry:
    return SurfaceEntry(name, "expose", where)


def _lock(name: str, reason: str) -> SurfaceEntry:
    return SurfaceEntry(name, "lock", reason)


def _irrelevant(name: str, reason: str) -> SurfaceEntry:
    return SurfaceEntry(name, "irrelevant", reason)


_MODEL = "P3: the experiment's one model instance is passed everywhere; a candidate never names a model"
_BACKEND = "isolation: the runner's shell backend, rooted at the graded workdir with a scrubbed environment"
_HEADLESS = "run: trials are headless; a human-in-the-loop pause would end the trial unfinished"
_PERSISTENCE = "isolation: state kept between invocations would leak across trials (trial independence)"
_NO_GRAPH_CODE = "isolation: a prebuilt runnable or remote graph would run outside HIVE's guards and the gateway"
_HIVE_TOOLS = "the `tools` valve allowlist already selects tools, in every stack"

DEEPAGENTS_SURFACE = Surface(entries=(
    # create_deep_agent(...)
    _lock("create_deep_agent.model", _MODEL),
    _expose("create_deep_agent.tools", "extension tools (BaseTool or plain callable); hosted/dict tools are refused (P12)"),
    _expose("create_deep_agent.system_prompt", "SYSTEM.md"),
    _expose("create_deep_agent.middleware", "extension middleware, [valves.main] middleware, plus runner-built "
            "middleware from the valve tables"),
    _expose("create_deep_agent.subagents", "subagents/<name>.md and the general-purpose valves"),
    _expose("create_deep_agent.skills", "skills/<name>/SKILL.md"),
    _expose("create_deep_agent.memory", "memory/AGENTS.md (a per-trial copy)"),
    _irrelevant("create_deep_agent.permissions", "with an execute-capable backend the shell bypasses file rules, and "
                "'interrupt' needs a human; " + _HIVE_TOOLS),
    _lock("create_deep_agent.backend", _BACKEND),
    _lock("create_deep_agent.interrupt_on", _HEADLESS),
    _lock("create_deep_agent.response_format", "run: the suite owns the final answer's shape; a structured run ends "
          "on a tool message the completion check rejects"),
    _irrelevant("create_deep_agent.state_schema", "extension middleware adds state keys with its own state_schema"),
    _irrelevant("create_deep_agent.context_schema", "the runner passes no run context"),
    _lock("create_deep_agent.checkpointer", _PERSISTENCE),
    _lock("create_deep_agent.store", _PERSISTENCE),
    _irrelevant("create_deep_agent.debug", "LangGraph debug printing; no effect on the run"),
    _lock("create_deep_agent.name", "run: the main agent is 'main' in the trace, so every model call can be attributed"),
    _lock("create_deep_agent.cache", _PERSISTENCE),
    # FilesystemMiddleware: built by the runner for every stack.
    _lock("FilesystemMiddleware.backend", _BACKEND),
    _expose("FilesystemMiddleware.system_prompt", "prompts/filesystem.md"),
    _expose("FilesystemMiddleware.custom_tool_descriptions", "tool_descriptions/<tool>.md"),
    _expose("FilesystemMiddleware.tool_token_limit_before_evict", "[valves.filesystem]"),
    _expose("FilesystemMiddleware.human_message_token_limit_before_evict", "[valves.filesystem]"),
    _lock("FilesystemMiddleware.max_execute_timeout", "run: bound to the trial's time limit"),
    _expose("FilesystemMiddleware.grep_max_count", "[valves.filesystem]"),
    _irrelevant("FilesystemMiddleware.tools", _HIVE_TOOLS),
    _irrelevant("FilesystemMiddleware.offload_binary_content", "tasks are text; there are no image or PDF blobs"),
    _irrelevant("FilesystemMiddleware._permissions", "see create_deep_agent.permissions"),
    # SubAgentMiddleware: built by deepagents from the subagent specs.
    _lock("SubAgentMiddleware.backend", _BACKEND),
    _expose("SubAgentMiddleware.subagents", "subagents/<name>.md and the general-purpose valves"),
    _irrelevant("SubAgentMiddleware.system_prompt", "deepagents passes none; SYSTEM.md carries any delegation advice"),
    _expose("SubAgentMiddleware.task_description", "tool_descriptions/task.md"),
    _irrelevant("SubAgentMiddleware.private_state_keys", "deepagents fills it from the middleware state schemas"),
    _irrelevant("SubAgentMiddleware.state_schema", "see create_deep_agent.state_schema"),
    # SummarizationMiddleware (deepagents'): built by the runner for every stack.
    _lock("SummarizationMiddleware.model", _MODEL),
    _lock("SummarizationMiddleware.backend", _BACKEND),
    _expose("SummarizationMiddleware.trigger", "[valves.summarization] trigger"),
    _expose("SummarizationMiddleware.keep", "[valves.summarization] keep"),
    _irrelevant("SummarizationMiddleware.token_counter", "the approximate counter is kept; trigger and keep tune it"),
    _expose("SummarizationMiddleware.summary_prompt", "prompts/summary.md"),
    _expose("SummarizationMiddleware.trim_tokens_to_summarize", "[valves.summarization]"),
    _expose("SummarizationMiddleware.truncate_args_settings", "[valves.summarization.truncate_args]"),
    _lock("SummarizationMiddleware.summarizer", _MODEL),
    _expose("TruncateArgsSettings.trigger", "[valves.summarization.truncate_args]"),
    _expose("TruncateArgsSettings.keep", "[valves.summarization.truncate_args]"),
    _expose("TruncateArgsSettings.max_length", "[valves.summarization.truncate_args]"),
    _expose("TruncateArgsSettings.truncation_text", "[valves.summarization.truncate_args]"),
    _expose("SummarizationToolMiddleware.summarization", "[valves.summarization] compact_tool (the stack's own "
            "summarization)"),
    _irrelevant("SummarizationToolMiddleware.system_prompt", "a nudge about the tool; SYSTEM.md and "
                "tool_descriptions/compact_conversation.md do the same"),
    # SkillsMiddleware: built by the runner for every stack with skills.
    _lock("SkillsMiddleware.backend", _BACKEND),
    _expose("SkillsMiddleware.sources", "skills/ (main and general-purpose) and a subagent's `skills`"),
    _expose("SkillsMiddleware.system_prompt", "prompts/skills.md"),
    _expose("SkillsMiddleware.tools", "[valves.skills] gated_tools"),
    # MemoryMiddleware: main agent (and forks) only.
    _lock("MemoryMiddleware.backend", _BACKEND),
    _expose("MemoryMiddleware.sources", "memory/AGENTS.md"),
    _irrelevant("MemoryMiddleware.add_cache_control", "Anthropic prompt-cache markers; the model is OpenAI's"),
    _expose("MemoryMiddleware.system_prompt", "prompts/memory.md"),
    # RubricMiddleware: built by the runner when rubric/RUBRIC.md exists.
    _lock("RubricMiddleware.model", _MODEL),
    _expose("RubricMiddleware.system_prompt", "rubric/GRADER.md"),
    _irrelevant("RubricMiddleware.tools", "the grader judges the transcript; extensions can't build tools for it"),
    _lock("RubricMiddleware.grader_middleware", "run: HIVE's guards (tool allowlist, tool errors, step limit)"),
    _irrelevant("RubricMiddleware.grader_context_schema", "the runner passes no run context"),
    _irrelevant("RubricMiddleware.grader_state_schema", "only used with build_grader_state"),
    _irrelevant("RubricMiddleware.prepare_messages_for_grader", "code hook; the default transcript is used"),
    _irrelevant("RubricMiddleware.build_grader_state", "code hook; the default grader input is used"),
    _expose("RubricMiddleware.max_iterations", "[valves.rubric] max_iterations"),
    _irrelevant("RubricMiddleware.on_evaluation", "an observer callback; it can't change the run"),
    # TodoListMiddleware: built by the runner when [valves.planning] todo_list = true.
    _expose("TodoListMiddleware.system_prompt", "prompts/planning.md"),
    _expose("TodoListMiddleware.tool_description", "tool_descriptions/write_todos.md"),
    # Backends.
    _lock("LocalShellBackend.root_dir", "isolation: the trial's workdir, which the grader reads"),
    _lock("LocalShellBackend.virtual_mode", "isolation: keeps file tools inside the workdir"),
    _lock("LocalShellBackend.timeout", "run: the experiment's shell_timeout_s"),
    _expose("LocalShellBackend.max_output_bytes", "[valves.filesystem] max_output_bytes"),
    _lock("LocalShellBackend.env", "isolation: PATH, HOME, LANG and the trial marker only; never a credential"),
    _lock("LocalShellBackend.inherit_env", "isolation: see LocalShellBackend.env"),
    _lock("CompositeBackend.default", _BACKEND),
    _lock("CompositeBackend.routes", "isolation: per-trial copies of skills and memory, and the artifacts route"),
    _lock("CompositeBackend.artifacts_root", "isolation: evicted results and history go to the trace, not the graded "
          "workdir"),
    # Subagent specs.
    _expose("SubAgent.name", "subagents/<name>.md frontmatter"),
    _expose("SubAgent.description", "subagents/<name>.md frontmatter"),
    _expose("SubAgent.tools", "subagents/<name>.md frontmatter (a subset of the `tools` valve, without `task`)"),
    _lock("SubAgent.model", _MODEL),
    _expose("SubAgent.middleware", "subagents/<name>.md frontmatter (extension names; HIVE's guards always added)"),
    _lock("SubAgent.interrupt_on", _HEADLESS),
    _expose("SubAgent.skills", "subagents/<name>.md frontmatter (names under skills/)"),
    _irrelevant("SubAgent.permissions", "see create_deep_agent.permissions"),
    _expose("SubAgent.response_format", "subagents/<name>.md `response_schema` (a JSON schema file)"),
    _expose("SubAgent.system_prompt", "the body of subagents/<name>.md"),
    _expose("SubAgent.mode", "subagents/<name>.md frontmatter (isolated or fork)"),
    _lock("CompiledSubAgent.name", _NO_GRAPH_CODE),
    _lock("CompiledSubAgent.description", _NO_GRAPH_CODE),
    _lock("CompiledSubAgent.runnable", _NO_GRAPH_CODE),
    _lock("CompiledSubAgent.mode", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.name", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.description", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.graph_id", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.url", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.headers", _NO_GRAPH_CODE),
    _lock("AsyncSubAgent.mode", _NO_GRAPH_CODE),
    # The harness profile: registered by the runner from candidate data, never by candidate code.
    _irrelevant("HarnessProfile.base_system_prompt", "SYSTEM.md does the same, and the base would replace every "
                "subagent's own prompt"),
    _expose("HarnessProfile.system_prompt_suffix", "PROMPT_SUFFIX.md"),
    _expose("HarnessProfile.tool_description_overrides", "tool_descriptions/<tool>.md"),
    _irrelevant("HarnessProfile.excluded_tools", _HIVE_TOOLS),
    _expose("HarnessProfile.excluded_middleware", "[valves.summarization] enabled = false (the only removable entry "
            "worth removing)"),
    _irrelevant("HarnessProfile.extra_middleware", "the runner adds middleware to each stack explicitly"),
    _expose("HarnessProfile.general_purpose_subagent", "the general_purpose_* valves"),
    _expose("GeneralPurposeSubagentProfile.enabled", "general_purpose_subagent"),
    _expose("GeneralPurposeSubagentProfile.description", "general_purpose_description"),
    _expose("GeneralPurposeSubagentProfile.system_prompt", "prompts/general_purpose.md"),
))  # fmt: skip
