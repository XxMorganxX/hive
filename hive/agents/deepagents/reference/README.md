# Deep Agents API reference (vendored, read-only)

The framework's own source for the API a Deep Agents candidate configures and extends, copied
byte for byte from HIVE's pinned venv (`.venvs/deepagents`, built by
`scripts/setup-framework-venvs.sh deepagents` from `hive/agents/deepagents/requirements.txt`).
The overseer gets a read-only copy as `context/reference/`, so it can read the real signatures,
defaults and default prompts instead of an excerpt. Start with `EXTENSIONS_API.md` (the
extension guide) and `VALVES.md`; come here for anything they leave out.

Why vendored instead of read from the install: it is reproducible (P13), it is reviewed like code
(P11), and the overseer's sandbox can't read the venv. `tests/test_deepagents_surface.py` checks
every file below against the pinned venv, so a version bump that changes one fails until this copy
is refreshed. Don't reformat these files: the check is byte for byte.

## Versions

- deepagents 0.7.28
- langchain 1.4.6
- langgraph 1.2.16 (`langgraph/types.py`)
- langgraph-prebuilt 1.1.1 (`langgraph/prebuilt/tool_node.py`)

## Files and why each is here

Paths are relative to the venv's `site-packages/` and to this directory.

| File | What to read it for |
|---|---|
| `deepagents/graph.py` | `create_deep_agent`: how every stack is assembled, where your middleware lands, how subagent specs are filled in (model inheritance, fork mode, prompt assembly with the profile suffix) |
| `deepagents/middleware/subagents.py` | `SubAgent` keys, the `task` tool and its description template (`{available_agents}`), fork semantics, the general-purpose subagent's stock prompt and description |
| `deepagents/middleware/summarization.py` | `SummarizationMiddleware` (trigger, keep, trim, argument truncation, the default summary prompt) and `SummarizationToolMiddleware` (`compact_conversation`) |
| `deepagents/middleware/filesystem.py` | the file and `execute` tools: default descriptions (what `tool_descriptions/<tool>.md` replaces), eviction of large results, grep limits |
| `deepagents/middleware/skills.py` | `SkillsMiddleware`: the skills prompt template, pinned skills, skill-gated tools (`metadata.include_tools`) |
| `deepagents/middleware/memory.py` | `MemoryMiddleware`: the memory prompt template (`{agent_memory}`) |
| `deepagents/middleware/rubric.py` | `RubricMiddleware`: the grade-and-revise loop, the default grader prompt, verdicts |
| `deepagents/profiles/harness/harness_profiles.py` | `HarnessProfile` fields (the runner builds the profile from your files) |
| `deepagents/backends/local_shell.py` | how `execute` runs commands and caps output |
| `langchain/agents/middleware/types.py` | `AgentMiddleware`, its hooks, `ModelRequest`, `ModelResponse`, `hook_config`, the decorators |
| `langchain/agents/middleware/__init__.py` | what `langchain.agents.middleware` exports |
| `langchain/agents/middleware/todo.py` | `TodoListMiddleware` (`write_todos`) and its default prompt and tool description |
| `langchain/agents/middleware/tool_call_limit.py`, `langchain/agents/middleware/model_call_limit.py`, `langchain/agents/middleware/tool_retry.py`, `langchain/agents/middleware/model_retry.py`, `langchain/agents/middleware/tool_error.py`, `langchain/agents/middleware/context_editing.py` | shipped middleware an extension may use or subclass |
| `langchain/agents/structured_output.py` | how a subagent's `response_schema` becomes structured output |
| `langgraph/prebuilt/tool_node.py` | `ToolCallRequest` (what `wrap_tool_call` receives) |
| `langgraph/types.py` | `Command` (a state update from a tool hook) |

## Licenses

All four distributions are MIT licensed, copyright LangChain, Inc. Their license texts are in
`LICENSES/`: `deepagents-0.7.28.txt`, `langchain-1.4.6.txt`, `langgraph-1.2.16.txt` and
`langgraph-prebuilt-1.1.1.txt`, copied from each distribution's `*.dist-info/licenses/LICENSE`.
