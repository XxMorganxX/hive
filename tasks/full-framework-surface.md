# Open each framework's full customization surface to the overseer

## Goal

The user's call: the valve catalogs are far too narrow. Every customizable feature of Pi, Deep Agents and Strands that can affect task performance must be editable by HIVE's overseer. Extensions are the main example: Pi extensions can change nearly any part of Pi's runtime, and those are the levers that will move scores.

Today (2026-10-19), besides extensions, the simple settings in `[valves]` are:
- **Pi:** `tools`.
- **Deep Agents:** `tools`, `general_purpose_subagent`.
- **Strands:** `tools`, `conversation_window`.

Extensions exist for all three but are fenced:
- **Pi:**
  - extensions are single files directly in `extensions/`;
  - `settings.json` is pinned to defaults (compaction, retry, shell…);
  - prompt templates and context files (`AGENTS.md`) are switched off;
  - the API reference the overseer gets is a ~400-line excerpt of `types.d.ts`.
- **Deep Agents / Strands:** the runner hardwires most constructor and middleware options.

## Approach

1. **Inventory** (3 parallel researchers, one per framework). Each produces a complete table of the framework's customization points at the pinned version. Every point is classified as one of:
   - **EXPOSE:** it can affect task performance;
   - **LOCK:** with the principle that requires it;
   - **IRRELEVANT:** UI-only in headless mode.

   Each researcher also checks every restriction the adapter puts on extensions: is it necessary, or can it be lifted? Reports are working notes in the session scratchpad and are not kept.
2. **Spec** the widened surface here and in `docs/FOUNDING_PRINCIPLES.md` §5, plus each adapter's `VALVES.md`.
3. **Implement test-first.** Each adapter is a disjoint set of files, so the three can proceed in parallel. Shared contract changes are made first, by me.
4. **Verify:**
   - the full suite;
   - offline framework runs with the scripted model;
   - a drift test that fails when the pinned framework has a setting HIVE hasn't classified.

## Decisions

- **Default stance flips from "allow what's listed" to "allow everything except what a principle locks".** Every LOCK names its principle:
  - **P3:** the model, effort and provider;
  - **P12:** spend and call limits;
  - **isolation:** secrets, user config, the host;
  - **experiment run settings:** timeouts, framework version.

  Anything else harness-shaped is a valve.
- **Tracking stays as is.** Candidate = directory, id = content hash, `validate` rejects unknown entries. A wider surface means more allowed entries, not looser checking.
- **Classification is checked, not just documented.** Each adapter keeps a machine-readable table of every native option, each marked expose / lock (with reason) / irrelevant. A test compares it against the pinned framework, so a version bump can't silently add an unclassified knob.

## Progress log

- 2026-10-19: Baseline observed: 1392 tests pass. Launched three inventory researchers (Pi, Deep Agents, Strands).
- 2026-10-19: **Deep Agents inventory landed** (reported). HIVE exposes about 4 of roughly 60 performance-relevant knobs. The gaps:
  - **Custom subagents:** declarative `SubAgent` specs, with `model` locked (P3).
  - **Harness-profile settings:** tool-description overrides, the prompt suffix, and the general-purpose subagent's prompt.
  - **Summarization:** the runner forbids constructing it, so no candidate can tune it.
  - **Missing features:** planning (`write_todos`) and the rubric self-grading loop.
  - **Extension limits:** extensions must be single files, and their middleware reaches only the main agent.

  **Checked offline by the researcher** (reported): HIVE's guards reach a declarative subagent, covering the call count, the allowlist, the recursion limit and the profile suffix.

  **Bugs found:**
  - Evicted tool results and history land in the graded workdir (`large_tool_results/`, `conversation_history/`).
  - Trace lines carry no agent name.
  - `max_execute_timeout` is never set.
- 2026-10-19: **Strands inventory landed** (reported). A candidate controls 3 of the 34 `Agent(...)` parameters.
  - **`conversation_window` barely acts during a run.** The settings that do act are hardwired (`per_turn`, `pin_first`, proactive compression, result truncation).
  - **No candidate can set** `context_manager`, `interventions`, `background_tasks`, `tool_executor` or structured output.
  - **Multi-agent is already reachable through extensions, but outside HIVE's guards.** The child agents get no trace, no model guard, Strands' default retry and no turn cap, and their messages aren't saved (P6).
  - **There are three P3 holes:**
    - the static check misses `agent.aux_model =` and `importlib`;
    - the runtime guard covers only the top agent;
    - the gateway doesn't pin sampling and output parameters.
  - **Some calls are missing from the trace** (the summarizer, structured-output `parse`), though the gateway still bills them.
  - **Proposals:**
    - patch `strands.Agent.__init__` in the runner so every agent gets HIVE's guards under an agent label;
    - pin sampling parameters at the gateway, for every framework;
    - a `topology.toml` for sub-agents, Swarm and Graph, with no model key.

- 2026-10-19: **Pi inventory landed** (reported). An offline probe confirmed the user's point: an extension shares the running Pi's classes, so it can monkeypatch compaction, retry, the tool registry, prompt assembly, side model calls and child agents.

  **What blocks it today:**
  - single-file extensions;
  - an excerpt of the API, with 13 of 29 events catalogued;
  - all `settings.json` keys pinned;
  - a ban on `before_provider_request`;
  - runs that end on a `terminate: true` tool being scored `agent_error`.

  **Bugs found:**
  - `<workdir>/.pi/settings.json` overrides the pinned settings;
  - child-agent sessions are deleted with the temp agent dir (P6);
  - candidate code can rewrite `stopReason` before HIVE reads it.

- 2026-10-19: **Shared changes landed** (me, test-first; observed green):
  - **Gateway sampling pin.** `policy._check_sampling` refuses with `sampling_not_allowed`, which is a violation. There are 13 refusal cases and 4 harness-parameter pass cases. The real-SDK Strands gateway tests still pass.
  - **`ExtensionSpec.package_entries` and `reference_dir`, plus `OverseerBrief.reference_dir`:**
    - `expected_extension_files` returns packages by directory;
    - the guide explains packages and points to `context/reference/`;
    - the loop fills `reference_dir` into the brief;
    - the Claude Code overseer copies it into `context/reference/` after path rewriting.
  - **`hive/agents/surface.py`:** `Surface` and `SurfaceEntry`. A lock must cite `P3:`, `P12:`, `isolation:` or `run:`. It provides `unclassified()` and `render_locks()`.
  - **Docs:** `docs/FOUNDING_PRINCIPLES.md` §5.2 (sampling pin, packages, reference, surface rule).
  - **Coordination:** another session is editing `README.md`, `docs/FOUNDING_PRINCIPLES.md` and `tasks/scaffold-contracts-and-loop.md` (Harness² adoption notes). My doc edits are targeted and keep theirs. Commits stage only this task's files.
- 2026-10-19: Dispatched three implementers in parallel on disjoint files: Pi, Deep Agents, Strands. Each works from this spec and its researcher's report, test-first and offline.

- 2026-10-19: **Pi landed** (implementer). I re-ran its tests: 431 pass (observed), including real-binary runs through the gateway.
  - **Settings:** the `settings.json` allowlist (9 keys) is merged over a locked block. That block names the experiment model, so a child agent defaults to it, and `transport: "sse"` keeps traffic as plain HTTP the gateway sees.
  - **Workdir guard:** a `<workdir>/.pi/` settings file makes the trial `agent_error` before Pi starts, rather than being moved aside: a missed restore would change what is graded.
  - **New candidate files:** prompt templates; single-file skills (they need a frontmatter `name:`); extension packages.
  - **Lifted:** the `before_provider_request` ban.
  - **New behavior:** runs that end on a `terminate` tool count as completed, and child-session traces are kept.
  - **Reference:** a 1.1 MB vendored reference, byte-checked against the install.
  - **Surface:** `PI_SURFACE` has 155 entries, with drift tests.

  **Gap it found:** `registerProvider` plus pi-ai's in-process faux provider answers with no network call, so the gateway never sees it.
  - **Fix (me, test-first, every framework):** a gateway trial that *completes* without one 2xx call is `model_mismatch`. One existing test (lower-bound spend) completed with only an unfinished call; it now makes one answered call first, and its subject is unchanged.

  **Still open** (Pi-only, noted, not fixed):
  - a partial bypass (some faux replies alongside real ones) needs a count cross-check between session messages and ledger calls;
  - `ctx.abort()`/`ctx.compact()` mid-run is reported as `provider_error`, though the candidate caused it;
  - `message_end` can rewrite `stopReason` (the witness extension, deferred).

- 2026-10-19: **Deep Agents landed** (implementer). I re-ran its tests plus `test_extensions`: 267 pass (observed, about 8 min, because runner tests start real venv runs).
  - **New candidate files:** declarative subagents; tool-description overrides; prompt templates checked for their placeholders; `PROMPT_SUFFIX.md`; `memory/AGENTS.md`; and a rubric, which is on when `rubric/RUBRIC.md` exists.
  - **New valve tables:** summarization, filesystem, planning, skills and main.
  - **Per-stack builds:** each stack (main, general-purpose, each subagent) gets a fresh `extension()` call. Guards apply in every stack and around the rubric grader.
  - **Extension packages:** loaded under a private meta-path namespace.
  - **Artifacts:** they now go to `<trace_dir>/artifacts`.
  - **Tracing:** `model_call` lines carry `agent`.
  - **Reference and surface:** a 924 KB reference with byte checks, and `DEEPAGENTS_SURFACE` with drift tests.

  **Deviations I accept:**
  - `prompts/planning.md` added.
  - `general_purpose_middleware`: the general-purpose subagent now runs the extensions, rather than bypassing them.
  - The general-purpose subagent gets all skills, as stock deepagents does.
  - Extensions may not build their own agents (`create_deep_agent`, `create_agent`, subagent and rubric middleware, …). Extensions never get a model handle anyway (P3). Declarative subagents are the route, and depth > 1 waits for `topology.yaml`.

  **Not tested:** the request shape of the rubric's and `response_schema`'s structured output through the gateway. It is `text.format`, which policy allows.

- 2026-10-19: **Strands landed** (implementer).
  - **Every agent guarded:** `AgentGuard` patches `strands.Agent.__init__`, so every agent in the process gets the experiment model, the HIVE hooks and retry, a per-agent turn cap and saved messages (`messages/<label>.json`). That covers roles, extension-built children, Swarm/Graph nodes and SDK-internal agents.
  - **Valve tables:**
    - `[valves.context]`: 6 kinds, keys checked against the kind, `conversation_window` kept as an alias;
    - `[valves.tool_execution]`.
  - **New tools and files:** `tool_descriptions/`, the `notebook` tool, and `agents/<role>/` roles offered as agents-as-tools.
  - **Extensions:** packages; `extension()` may return plugins and intervention handlers.
  - **Reference and surface:** a 1.0 MB reference, and `STRANDS_SURFACE` (124 entries) with drift tests.

  **Deviations I accept:**
  - Locked options asked for explicitly are refused, not silently overridden: sandbox, retry, storage, session and memory managers.
  - A static import ban enforces the isolation locks on network tools, MCP, A2A and `strands.session`.
  - The model-config snapshot is taken right after the model is built.
  - An agent over its turn cap ends with a HIVE message and `end_turn`, and its caller continues.

  **Not run-tested:** the GoalLoop judge and the steering agent (covered by the class patch); background tasks through the gateway.
- 2026-10-19: **Final verification (observed):** the full `uv run pytest -q` gives **1765 passed** in 11m50s (baseline 1392). The project has no linter configured. Vendored references:
  - Pi: 144 files, 1.1 MB;
  - Deep Agents: 26 files, 924 KB;
  - Strands: 96 files, 1.0 MB.

  The one host path in them comes from Pi's upstream example, not this machine. Nothing is committed yet.

## Next

- **A per-trial dollar cap at the gateway.** Multi-agent candidates make budget estimates calibrated from the seed too low.
- **An adversarial review of the widened surface,** like the earlier adapter review. The new attack surface is the guards on every agent and stack, package import isolation, and the Pi partial-bypass cross-check.
- **A real run** of one non-stock candidate per framework (a subagent, a compaction setting, a package extension) on a suite with headroom.

## Spec (2026-10-19)

### The rule

**Anything harness-shaped is a valve. A LOCK must name the principle that requires it:**
- **P3:** the model, effort, provider and sampling parameters;
- **P12:** cost-changing parameters (retries, tiers, hosted tools);
- **isolation:** secrets, host config, the network beyond the gateway;
- **experiment run settings:** timeouts, the framework version, turn and call ceilings.

**What tracking needs is unchanged:** a candidate is a directory, its id is a content hash, and `validate` rejects unknown entries. The allowlists get longer; they don't get looser.

### Shared changes (I make these first, test-first)

1. **The gateway pins sampling parameters (P3, every framework).**
   - Refused unless absent:
     - `temperature`, `top_p`, `frequency_penalty`, `presence_penalty`, `logit_bias`, `seed`;
     - `verbosity` (chat) and `text.verbosity` (responses);
     - non-text `modalities`, `audio`;
     - `prediction` (rejected prediction tokens are billed: P12).
   - **Left to the harness:**
     - `max_output_tokens` / `max_tokens` / `max_completion_tokens`, `stop`;
     - `parallel_tool_calls`, `tool_choice`, `truncation`;
     - prompt-cache keys, `reasoning.summary`.

     They bound or route output; they don't change the model. Pi sends `max_output_tokens` itself to cap compaction summaries.
   - **With this,** the gateway is a sound P3 boundary for anything candidate code constructs. Pi's static ban on `before_provider_request` can then go: every real provider goes through the gateway (`ExperimentConfig.uses_gateway`).
2. **Extension packages.**
   - `ExtensionSpec.package_entries` names the files that make a directory `extensions/<name>/` a single extension: Pi `index.ts`/`index.js`; Python `__init__.py`.
   - `expected_extension_files` returns entry units:
     - direct files: `extensions/<name>.<suffix>`;
     - packages: `extensions/<name>`, the directory;
     - anything else inside a package is a helper: a module or a data file.
   - Load reports name packages by directory.
3. **Pinned reference sources for the overseer.**
   - `ExtensionSpec.reference_dir` is a directory vendored in the repo under the adapter: the framework's own API source and docs at the pinned version.
   - `OverseerBrief.reference_dir` carries it, and the Claude Code overseer copies it into `context/reference/`.
   - **Why vendored, not read from the install:** it's reproducible (P13), reviewed like code (P11), and readable from the sandbox.
   - **A drift test per adapter** checks the vendored copy against the installed framework when it is present.
4. **Surface classification per adapter.**
   - A `SURFACE` table in each adapter lists every native option at the pinned version. Each is marked `expose` / `lock:<principle>` / `irrelevant:<why>`.
   - A drift test enumerates the installed framework's options and fails on any option the table doesn't classify.
   - `VALVES.md` lists the locks and their reasons.

### Per framework (implementers, in parallel, on disjoint files)

- **Pi:**
  - **Settings:** a candidate `settings.json`, limited to an allowlist:
    - `compaction.{enabled,reserveTokens,keepRecentTokens}`;
    - `steeringMode`, `followUpMode`;
    - `shellCommandPrefix`;
    - `shellPath` (`/bin/bash` or `/bin/sh`);
    - `images.{autoResize,blockImages}`.

    It is merged over an explicit locked block (retry, transport, `thinkingBudgets`, defaults, packages).
  - **New files and extension forms:**
    - `prompts/<name>.md` prompt templates;
    - single-file skills;
    - extension packages (`extensions/<name>/index.ts` plus modules). A `package.json` and any `skills/`, `prompts/` or `themes/` inside a package are rejected, so nothing loads unvalidated.
  - **Lifted:**
    - the `before_provider_request` ban;
    - `terminate: true` tool endings now count as completed, with `final_text` = the tool's text.
  - **Guards and evidence:**
    - a `<workdir>/.pi/` guard;
    - child-session traces kept (`PI_CODING_AGENT_SESSION_DIR`, plus copying the agent dir's `sessions/`);
    - the model check reads every session.
  - **Reference and catalog:** a vendored `.d.ts` tree, `extensions.md` and the examples, plus a preface covering all 29 events and every `pi.*` method with headless semantics.
  - **Compaction estimate:** it reads the candidate's `reserveTokens`.
  - **Rejected:**
    - `AGENTS.md` (Pi also scans host ancestors of the workdir; `APPEND_SYSTEM.md` covers it);
    - `[pi.flags]` (the candidate owns the extension code, so flags are redundant).
  - **Deferred:** the trusted witness extension.
- **Deep Agents:**
  - **New candidate files:**
    - `subagents/<name>.md` (frontmatter: description, tools, skills, middleware, mode; never `model`);
    - `tool_descriptions/<tool>.md`;
    - `prompts/{filesystem,skills,memory,summary,general_purpose}.md`;
    - `PROMPT_SUFFIX.md` and `memory/AGENTS.md`.
  - **New valve tables:**
    - `[valves.filesystem|summarization|planning|skills|rubric|main]`;
    - `general_purpose_description`.
  - **Extensions:**
    - packages;
    - one `extension()` instance per stack;
    - plain-callable tools.
  - **Guards:** the HIVE guards reach every stack and the rubric grader.
  - **Fixes:**
    - `artifacts_root` moves out of the graded workdir;
    - `model_call` trace lines get an agent label;
    - `max_execute_timeout` is bound to the trial timeout.
  - **Deferred:** depth > 1 (with `topology.yaml`).
- **Strands:**
  - **Every agent guarded:** `strands.Agent.__init__` is patched, so every agent the process builds gets:
    - the experiment model; `aux_model`, session and memory managers are refused;
    - HIVE retry and the sandbox;
    - `HiveHooks(label)`, giving a trace, the model guard and a per-agent turn cap;
    - its messages saved.

    This covers children built by extensions, the SDK's sub-agents, judges, Swarm and Graph.
  - **Tracing:** the recording client wraps `beta...parse`, and `model_call` lines carry the agent label.
  - **New valve tables:**
    - `[valves.context]`: the manager kind and its parameters;
    - `[valves.tool_execution]`: the executor and background tasks.
  - **New files and tools:**
    - `tool_descriptions/<tool>.md`;
    - the `notebook` tool;
    - declarative `agents/<role>/` (`SYSTEM.md` + `agent.toml`), exposed as agents-as-tools.
  - **Extensions:**
    - packages;
    - `extension()` may return a list of plugins and intervention handlers.
  - **Deferred:**
    - declarative Swarm/Graph: reachable now through guarded extensions, and a declarative form comes with `topology.yaml`;
    - structured output and priming messages.

### Decided by principle, not asked

- **`parallel_tool_calls` and `max_output_tokens` are harness valves.** P3 freezes the model's distribution (sampling, effort). Output caps and tool-call routing are how a harness uses the model, and Pi sets `max_output_tokens` itself. Two researchers recommended freezing them; I didn't follow that, because frameworks set these fields themselves.
- **Depth > 1 topologies wait for `topology.yaml`.** Native depth-1 subagents (Deep Agents) and agents-as-tools (Strands) are in now.
- **Third-party packages for extensions stay out.** There's no install step (P13). Extensions may import the pinned environment, plus modules vendored inside the candidate.

## Open questions

- Budget estimates are calibrated from the seed, so they underestimate multi-agent candidates. A per-trial dollar cap at the gateway would bound this. Deferred, and noted for the next step.

## Out of scope

- The framework-neutral `topology.yaml` (still planned). Native multi-agent features (subagents, agents-as-tools) are in scope if a framework provides them.
- Container isolation (Harbor).
