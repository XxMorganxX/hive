# Adopt four ideas from Harness²: contrastive evidence, scoped proposals, trace-anchored rationales, isolation

## Goal

Flag four ideas from the Harness² paper for later development, each with a design sketch good enough to start from. Evidence and the full comparison are in [docs/research/harness2.md](../docs/research/harness2.md). **Ideas 1, 3 and 2 are implemented** (see the Progress log, 2026-10-20). Idea 4 is in its own log.

| # | Item | Priority |
|---|---|---|
| 4 | Container isolation with egress limited to the gateway | **First.** It blocks any number that matters. |
| 1 | Contrastive evidence in the overseer brief | High. Cheap, and the strongest signal in the paper. |
| 3 | Trace-anchored rationales, checked by the controller | Medium. Cheap. |
| 2 | Scoped multi-proposal generations, as an option | Medium. It needs the noise-floor run first (see its notes). |

## Approach

Each item stays inside an existing boundary. None of them adds a new contract role:

- 1 and 3 change the **controller** (brief building, proposal checks) and the **Claude Code overseer** (prompt).
- 2 changes the **loop** and the **experiment config**.
- 4 changes the **execution backend** and the **gateway**.

---

## 1. Contrastive evidence: show the overseer what its earlier edits did

**Problem.** Today the brief carries only the incumbent's search traces (`hive/loop.py:403`). A rejected child appears only as a history row (score, decision, rationale). The overseer never sees *how* an edit changed behavior, only that it didn't win. Harness²'s "direct refinement" ablation, with no contrasts, fell below the base harness.

**Design sketch**
- **What the brief adds:** `context/attempts/gen-<NNN>/` for the last `[overseer] attempt_evidence_generations` evaluated children (default 2; 0 restores today's brief). Each one holds:
  - `diff.patch`: the child against its parent;
  - `report.json`: the child's search report;
  - `evidence/`: its trial traces and workdirs, copied through the same `_copy_evidence` filter.
- **Which children:** promoted and rejected alike. When a child was promoted, its parent's traces are the "before" side, so keep the parent's report too.
- **Matched conditions come for free.** Parent and child ran on the same search split, k, model and gateway rules.
- **Contract:** `OverseerBrief` gains `attempts: Sequence[AttemptEvidence]` (generation, candidate id, parent id, decision, diff path, report path, evidence dir). It's empty by default, so the null overseer and existing tests are unaffected.
- **Prompt (`hive/overseers/claude_code/prompt.md`):**
  - a step between 2 and 3: "for earlier attempts, compare the child's traces with its parent's on the same tasks";
  - a rule: "weigh the k trials of a task as one distribution; a defect in 1 of k trials is not a pattern."

**Constraints**
- **Search split only.** Children are never scored on held-out, but the copy must assert it (P7).
- **Bounded size.** Cap total copied bytes. The overseer's context and per-proposal dollar cap are the real limits.

**Tests to write first**
- the brief includes the last N attempts with diffs;
- no held-out paths are ever copied;
- `attempt_evidence_generations = 0` reproduces today's brief exactly.

## 2. Scoped multi-proposal generations (option, off by default)

**Problem.** One unscoped proposal per generation tends to circle one idea (P11). Harness²'s largest ablation was scoping: two editors with different remits beat two generic ones by about 3 points.

**Design sketch**
- **Config:** `[overseer] scopes = []`. An empty list means one unscoped proposal per generation, which is today's behavior. Otherwise, one proposal per listed scope per generation.
- **Scope text** lives in one file per scope next to the prompt: `hive/overseers/claude_code/scopes/<name>.md`. It's injected into the prompt as a "Your remit" section, which keeps prompts in a single source of truth.
- **Suggested default scope set for HIVE's research axis:**
  - `topology`: roles, delegation, fan-out, coordination;
  - `single_agent`: prompts, tools, skills, extensions.

  An alternative is Harness²'s split, `invariant` vs `domain`.
- **Independence.** Proposals in one generation run in separate workspaces, can run in parallel, and don't see each other. Each has its own per-proposal cap.
- **Evaluation.** Each surviving child is evaluated on search × k. Identical children deduplicate by content hash (P4) and are paid for once. Each is still one isolated change (P10).
- **Promotion.** Among the children that clear the margin over the incumbent (and are ≥ seed), promote the best.

**Open issues to settle before turning it on**
- **Winner's curse grows with N.** Taking the max of N noisy children inflates the winner. Either scale the margin with N, or wait for the lower-bound rule (P9). The null-overseer arm must run with the **same N**, so it measures this inflation directly.
- **Budget.** It's already modeled in §10 as `(1 + (G − 1) · N)`. The estimate gate must price all N children before starting the generation, or start only the ones that fit.
- **Valve diversity (P11).** Scopes give coarse diversity. Valve tracking is still needed within a scope.

**Tests to write first**
- `scopes = []` reproduces the single-proposal loop;
- N scopes produce N workspaces with distinct remit text;
- duplicate children are evaluated once;
- the estimate gate skips children that don't fit;
- the null overseer with N scopes yields N unchanged children, deduplicated to one evaluation.

## 3. Trace-anchored rationales, checked by the controller

**Problem.** `RATIONALE.md`'s "Observed" section is free text. Nothing ties an edit to evidence. Harness²'s editor rule is "every edit must trace to a moment in a trajectory".

**Design sketch (simple and mechanical, no LLM)**
- **Prompt:** "Observed" must cite at least one evidence path (`context/evidence/...` or `context/attempts/...`), optionally with a line range, for each claimed failure pattern.
- **Controller check, before any spend:**
  - parse the cited paths and verify that each exists inside the archived workspace's `context/`;
  - reject with a new status `unjustified` when there is no valid citation, alongside empty / invalid / unchanged / duplicate.
- **Recording:** store the cited task ids in the generation row. Analysis can then flag search-set overfitting, for example every edit motivated by the same one or two tasks.
- **Adapter `validate()` structural checks,** taken from Harness²'s discard rules:
  - every skill is reachable (a trigger or description that the framework actually loads);
  - every script or extension the candidate's text names actually ships.

**Limit.** That a path exists doesn't prove it's relevant. This is a floor and an audit trail, not proof. Relevance stays the selection rule's job.

**Tests to write first**
- a rationale with no citation is rejected as `unjustified` at no cost;
- a citation to a nonexistent path is rejected;
- a citation outside `context/` is rejected;
- valid citations are recorded in the generation row.

## 4. Container isolation with egress limited to the gateway (priority)

**Built:** see the working log, [container-isolation.md](container-isolation.md).

**Problem.** Trials run on the host. An agent with bash can read the repo, including `python_functions`' hidden cases, and has open network access. Harness²'s own validation run caught an executor downloading a benchmark's grading rubric. Already deferred in [scaffold-contracts-and-loop.md](scaffold-contracts-and-loop.md); this raises it to first.

**Requirements**
- **Agent containers.** Each trial runs in its own container. The only mount is the trial workdir: no repo, no suite data, no hidden tests.
- **Egress.** The network allows only the controller's model gateway. Everything else, DNS included, is denied. The gateway then becomes the only way out for model traffic and the only network path at all.
- **Verifiers in a separate container** (`environment_mode="separate"`, P7). Graders see the agent's output, never the reverse.
- **Credentials.** Containers get only the per-trial gateway token (already true). This also closes the `ps eww` gap noted in §5.2 of the principles.
- **Detection, not only prevention.** Log any denied egress attempt into the trial's record as a violation, the way the gateway does for model calls.

**Open questions**
- **Gateway reachability.** The gateway binds to localhost today, so containers need a reachable bind or a per-run Docker network. Check Harbor's `BaseEnvironment` for network-policy support before writing our own.
- **Policy for denied egress.** Does an attempt error the trial, or only get flagged? Default lean: flag it and count it in the report, since some frameworks probe the network on startup. Revisit once we see real data.

---

## Decisions

- 2026-10-19: **Scoped proposals are an option, off by default** (user decision). `scopes = []` keeps the single-proposal loop, so existing experiments don't change.
- 2026-10-19: **Container isolation is first priority** among these (user decision). Egress is limited to the gateway, not just "run in Docker".
- 2026-10-19: **The justification check is mechanical.** It checks that cited paths exist, with no LLM judge, because a judge would add cost and variance (P2) for a check that is only a floor.
- 2026-10-20: **Idea 2's winner's curse: keep the fixed margin for now.** Every child that clears the margin over the incumbent (and is ≥ seed) is eligible, and the best one is promoted. The null control must run with the same `scopes`, so the inflation is measured, not hidden. Scaling the margin waits for the lower-bound rule (P9).
- 2026-10-20: **Idea 4 defaults:**
  - `[execution] backend = "host" | "docker"`, defaulting to `host` so scripted dry runs and the offline test suite still work without Docker;
  - the real-run experiment files set `docker`;
  - `run_meta.json` and `summary.json` record the backend, so an unisolated result is labeled;
  - a denied egress attempt is flagged and counted on the trial, not errored.
- 2026-10-19: **Rejected: Harness²'s verifier-free selection and per-task adaptation.** HIVE has graders, and its research question needs one transferable harness. Compose and the cross-run library are deferred (see the research note).

## Progress log

- 2026-10-19: Read the Harness² paper (arXiv HTML, through a summarizing fetch) and a third-party setup review. The MarkTechPost article returned 403. Wrote the research note and this log. Flagged the items in FOUNDING_PRINCIPLES (P7, P10, P11, §6, §9). No code changed.
- 2026-10-20: Baseline observed: 1765 tests pass. The uncommitted full-framework-surface work is included. Snapshotted the working tree to a temporary commit that no branch points to (`86b738e`) and made two worktrees from it. Dispatched two implementers in parallel:
  - **overseer:** ideas 1 → 3 → 2, sequentially, because they share `loop.py`, the overseer and the contracts;
  - **isolation:** idea 4. Its working log is [container-isolation.md](container-isolation.md).

  I merge their diffs into the main tree myself. Neither commits.

- 2026-10-20 (overseer worktree): Plan for ideas 1, 3, 2, decided up front:
  - **Controller keys in `[overseer]`.** `attempt_evidence_generations`, `attempt_evidence_max_bytes`, `require_citations` and `scopes` sit in `[overseer]` as the spec names them, but they are the controller's, not the plug-in's. The config loader takes them out (as it does `kind`), so `ClaudeCodeSettings` still rejects unknown keys.
  - **Idea 1.** The loop keeps every evaluated child with its parent's evaluation. Each generation's bundle gets `attempts/<name>/` (`diff.patch`, `report.json`, `parent_report.json`, `evidence/`) for the children of the last K generations that evaluated one, most recent first. Only search evaluations under `evals/` are eligible, and the loop asserts it (P7). Evidence goes through `_copy_evidence`. A byte cap drops whole attempts' `evidence/` once it is reached, oldest first, and says so in a note. The Claude Code overseer copies them to `context/attempts/`, writes an `attempt.json` per attempt, and rewrites paths per evidence tree, so an attempt's own trial paths become relative to its own `evidence/`.
  - **Idea 3.** The check runs in the controller right after `_classify`'s validity, unchanged and duplicate checks, so those keep their more specific status. A citation is a `context/evidence/...` or `context/attempts/...` token in the `## Observed` section. After normalization, every citation must stay under one of those two roots and exist in the archived workspace, without leaving `context/` through a link, and at least one is required. The null control is exempt. It never edits, and its rationale is fixed. `require_citations = false` turns the check off, for a scores-only arm and for the fixture overseers in the loop tests.
  - **Idea 3, adapters.** Skills without a loadable description are already rejected by all three adapters. The new check is shared, `hive/agents/references.py`: any `extensions/...` or `skills/...` path that a candidate's Markdown names must ship in the candidate. Each `validate()` gets a one-line call, to keep the merge with the isolation worktree easy.
  - **Idea 2.** One row per proposal, with a `scope` field. Scoped directories are `gen-<NNN>-<scope>`, and unscoped ones keep `gen-<NNN>`. Each proposal gets its own bundle and workspace, run in order. Parallel runs are deferred: they buy wall-clock time only. Before proposing, the loop works out how many evaluations fit and proposes only for that many scopes. The rest are `over_budget`, not proposed, so no overseer money goes on children that can't be scored. Children are evaluated in scope order while each fits. Identical children within a generation are evaluated once, for the null control too. Promotion goes to the best eligible child, ties to the earlier scope. The overseer must declare `check_scopes()`, so a plug-in that ignores scopes is refused before any spend. It's an optional method, not a Protocol member, because the runtime-checkable Protocol would otherwise reject every existing third-party overseer.

- 2026-10-20 (overseer worktree): Baseline in this worktree, observed: the snapshot fails 7 tests, all in `test_pi_reference.py` and `test_pi_surface.py`, all with `FileNotFoundError` on `hive/agents/pi/reference/types/.../*.d.ts`. The cause predates this work. `.gitignore`'s `dist/` rule matches `hive/agents/pi/reference/types/pi-coding-agent/dist/`, so the vendored Pi type declarations were never in the snapshot commit. They exist only as ignored files in the main tree, so a fresh clone lacks them too. Not fixed here: it's outside this change, and the fix (a `!` exception in `.gitignore`) belongs with whoever owns the vendored reference.
- 2026-10-20 (overseer worktree): **Idea 1 implemented**, test first. The new loop and overseer tests failed first for the expected reason: no attempts in the brief, no `context/attempts/`. Three of them passed vacuously before the code existed, because they assert an absence: the zero-generations brief, no held-out data in attempts, and no outside paths in attempts. They guard against regressions.
  - **Contract.** `AttemptEvidence` (name, generation, scope, ids, decision, diff / report / parent report / evidence paths, origin, note), and `OverseerBrief.attempts`, default `()`.
  - **Loop.** It records an `_Attempt` for every evaluated child. `_brief` builds the bundle, and `_brief_attempts` copies the children of the last K generations that evaluated one. `_check_search_evidence` refuses any eval dir outside `evals/`, or any whose report isn't `split = "search"`. `_candidate_diff` is a `difflib` unified diff over content files, with no lineage. The byte cap, `attempt_evidence_max_bytes` (default 50 MB), is filled newest first, and a left-out attempt keeps its diff and reports, with a note.
  - **Deviation.** The spec says "keep the parent's report too" for promoted children. I keep it for **every** attempt as `parent_report.json`, because after a later promotion even a rejected child's parent is no longer the incumbent. `attempt.json`'s `parent_is_the_incumbent` says when the before-side traces are in `context/evidence/`. The parent's traces aren't copied a second time.
  - **Overseer.** `context/attempts/<name>/` holds `diff.patch`, `report.json`, `parent_report.json`, `evidence/` and `attempt.json`. Path rewriting is now per evidence tree: each tree's own trial paths become relative to its own evidence dir, and every other tree is redacted like the run dir. The prompt gains two conditional snippets, `attempts_prompt.md` (the context bullet) and `attempts_step.md` (the before/after comparison, inside step 2, so the numbering never breaks). It also gains an unconditional rule: weigh the k trials of a task as one distribution.
  - **Rejected alternative:** briefing the parent's traces again for each attempt. It doubles the bytes for little gain, since the parent is usually the incumbent.
  - **Tests changed deliberately:** none so far. The new default of 2 leaves existing expectations alone, because no existing test inspects a brief past generation 1 for attempts.

- 2026-10-20 (overseer worktree): **Idea 3 implemented**, test first. `tests/test_citations.py`, the citation loop tests and the per-adapter `does_not_ship` tests all failed first: missing module, no `unjustified` status, no problem reported.
  - **Check.** It lives in `hive/citations.py`, which is trusted, mechanical and does no I/O beyond `exists` / `resolve`. The rule text is in `hive/citation_rule.md`. A citation is a `context/evidence/...` or `context/attempts/...` token in `## Observed`, with an optional `:12`, `:12-30`, `#L12` or `#L12-L30` range.
  - **Rejected as `unjustified`, before any evaluation:** no Observed section; no citation; a path that normalizes outside the citable roots (`..`); a path that doesn't exist (dangling links included); a path that leaves `context/` through a link. `context/report.json` and the other summaries are neither counted nor refused.
  - **Recording.** The generation row records `citations` and `cited_task_ids`, with each task dir mapped back through `safe_task_dirname`.
  - **Telling the overseer.** The loop appends the citation rule to the brief's `selection_rule` only when the check applies, so the overseer is told the real rule. The prompt's Observed template asks for citations. `context/attempts/...` citations are only mentioned when attempts exist.
  - **Deviation: `[overseer] require_citations`,** default `true`. The spec has no switch. Without one, the check would reject every fixture overseer in the loop tests, and a scores-only baseline arm (§6.3) has no traces to cite.
  - **Tests changed deliberately.** `make_config` in `tests/test_loop.py` sets `require_citations=False`, and the citation tests turn it on. The row-fields test gained the two new fields.
  - **The null control is exempt.** It never edits, and its rationale is fixed.
  - **End to end.** The Claude Code overseer and the fake `claude` run through the loop: mode `edit` (no citation) gives `unjustified`, and the new mode `edit_citing` is evaluated.
  - **Adapters.** `hive/agents/references.py` flags any `extensions/...` or `skills/...` path (or `/skills/...`, Deep Agents' virtual form) that a candidate's Markdown names and the candidate doesn't ship. It's wired into the three adapters' `validate()` with one line each. The skill-reachability half was already covered: every adapter rejects a skill without a loadable name or description. Nothing new was needed there.

- 2026-10-20 (overseer worktree): **Idea 2 implemented**, off by default.
  - **Test first.** The 14 scoped loop tests, 6 `best_eligible` / rule tests and 7 overseer scope tests failed first. The config tests for `scopes` were written in the same step as the parser and passed on first run, so I never saw them fail.
  - **Config.** `[overseer] scopes = []`: distinct safe names, controller-owned.
  - **Remits.** `hive/overseers/claude_code/scopes/{topology,single_agent}.md`. Each goes into the prompt as "## Your remit" (`remit_prompt.md`) and into `context/remit.md`. The brief carries only the name, as `OverseerBrief.scope`.
  - **Scope check.** An overseer opts in with `check_scopes()`. The Claude Code one checks that each remit file exists. The null control takes any scopes. The loop refuses scopes for an overseer without the method, or for an unknown scope, before any spend.
  - **Loop.** `_generation` proposes every scope first, each from a fresh bundle built from the same rows, so no proposal sees another. It then evaluates, then calls `_promote`, which uses `hive.selection.best_eligible`: the highest eligible score, ties to the earlier scope. A child that cleared the bar but lost says so in its row. Every evaluated child becomes an attempt named `gen-<NNN>-<scope>`.
  - **Duplicates.** Identical children within a generation are scored once, for the null control too (status `duplicate`, with the twin's scores).
  - **Budget.** Only as many scopes are proposed as their evaluations fit together. The rest are rows with status `over_budget` ("not proposed"). Children whose evaluation no longer fits after the overseer's spend are `over_budget` too. Either case stops the run, as `over_budget` already did.
  - **Rule text.** `describe_rule(margin, proposals_per_generation)` appends `selection_rule_scoped.md` when N > 1.
  - **CLI.** The run summary counts generations, not rows ("0 of 2 generations (4 proposals: ...)").
  - **Tests changed deliberately:** the row-fields test gained `scope`.
  - **Deviation: sequential, not parallel, proposals.** Parallel runs buy wall-clock time only. Sequential runs keep spend accounting and the "fits" pre-check simple. Parallelism can come later inside `_generation` without touching the contracts.
  - **Recording limit.** A duplicate row records no citations, because the citation check runs only on a child that would otherwise be evaluated. The twin's row has them.
- 2026-10-20 (overseer worktree): Docs updated:
  - FOUNDING_PRINCIPLES: P10 and P11 state the rules; §5.4 has the brief, the workspace and `check_scopes`; §6 has the per-scope loop and the budget note; §6.1, §6.2, §8, §9 and §10 changed to match;
  - the README has a table of the four controller keys;
  - CLAUDE.md: rows 2 to 4 of the planned-work table removed;
  - the six real experiment files state the four keys explicitly, with the defaults. The dry runs keep the defaults implicitly.
- 2026-10-20: **Merged both worktrees into the main tree** (me).
  - **Overseer diff:** applied cleanly.
  - **Isolation diff:** merged file by file, three-way against the snapshot. 12 files conflicted, all of them adjacent additions, and each was resolved by keeping both sides. The exceptions:
    - `CLAUDE.md`: the planned-work table becomes a list of open follow-ups;
    - the §9 checklist: all three items are checked.
  - **Semantic check:** every evaluation, scoped children included, goes through `_Experiment._evaluate`, which passes the sandbox.
  - **Also:** `.gitignore` now un-ignores `hive/agents/pi/reference/types/**/dist/`, so the vendored Pi types a test needs are in a clone. This caused the 7 worktree failures.

## Open questions

- Idea 2: scale the margin with N, or wait for the lower-bound rule? For now the margin is fixed (Decisions, 2026-10-20). Revisit once a null-control run with the same scopes shows how much best-of-N inflates the winner.
- Ideas 1 and 3: is 50 MB the right default trace cap for real Pi traces? Measure on the first real run.
- Idea 4: Harbor's network-policy support, and gateway reachability from containers.

## Out of scope

- Compose (merging edits), the cross-run improvement library, and a Harness²-style optimizer baseline arm.
