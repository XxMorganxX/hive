# Authoring a bug_fix task

A task is one directory under `hive/suites/bug_fix/tasks/`. Adding a task means creating that directory: no registry entry and no test edit. The suite is at its final size of 50, though, so a new task replaces an old one and the splits are re-dealt (see [Splits](#splits)).

Check it with:

```bash
uv run python scripts/check-suite-tasks.py bug_fix <task-id>
```

It must print `ok    bug_fix/<task-id>` and exit 0. The test suite runs the same checks on every task (`tests/test_suite_tasks.py`).

## Directory format

```
tasks/<task-id>/
  task.toml     the task's settings (below)
  src/          the buggy program, exactly as the agent's working directory starts
  fix/          corrected copies of only the files the fix changes, at the same paths as in src/
  cases.json    the hidden test cases
```

Nothing else may sit in the task directory: keep generator scripts and notes in your own scratch space. `__pycache__/` and `.DS_Store` are ignored wherever they appear.

### task.toml

```toml
id = "sales_summary"          # must equal the directory name
split = "search"              # "search" while authoring; dealt by the procedure under Splits
difficulty = "medium"         # "easy" | "medium" | "hard" (rubric below)
theme = "parsing"             # one of the themes under Splits
entry = "report.py"           # path inside src/ of the module whose function the cases call
function = "summarize"        # the function the cases call
symptom = """
What goes wrong, in words, as a user or colleague would report it.
"""
```

Unknown keys are rejected, so a typo such as `dificulty` fails the check. Inside a `"""` string, end a line with `\` to join it to the next one.

### src/

- One module, or a module plus helpers. **Several source files are supported**: every `.py` file under `src/` is copied into the grading directory at its relative path, with the directory of `entry` first on `sys.path`, so `from parsing import parse_export` or `from pkg.prices import price` (with `pkg/__init__.py`) work as they would with `python report.py`. Put the bug in a helper when you want the agent to trace it there.
- Non-`.py` files (a `CHANGELOG.md`, a design note) are given to the agent but not copied for grading, so the code must never read them.
- A module name must not shadow the standard library (`csv.py`, `json.py`, `random.py`, ...); the loader rejects it.
- All text is UTF-8, no symbolic links, at most `MAX_SOURCE_BYTES` (64,000) bytes in all.
- Standard library only. No randomness, clock, network, file or environment access, and nothing printed: the hidden cases must give the same result every run.
- Docstrings and comments are part of the specification the agent reads. They must describe the correct behaviour, never the buggy one.

### fix/

The corrected version of each file the fix touches, at the same relative path as in `src/` (`fix/parsing.py` replaces `src/parsing.py`). Files that don't change are left out. `src/` with `fix/` laid over it must pass every hidden case. It is used only by the checks; agents and the overseer never see it.

### cases.json

```json
[
  {"args": ["order_id,product,quantity,unit_price\nA1,Mug,2,8.50\n"], "kwargs": {}, "expected": {"orders": 1, "skipped": 0, "products": {"Mug": {"quantity": 2, "revenue": 17.0}}}},
  {"args": [], "kwargs": {"csv_text": "..."}, "expected": "..."}
]
```

- Each case calls `function(*args, **kwargs)`; `kwargs` may be omitted.
- A case passes when the return value, after a JSON round trip, equals `expected` exactly. Tuples become lists, dict keys become strings, and `True`/`1` are different. Floats compare exactly, so only use floats the fixed code computes deterministically (a rounded money amount, say), never ones that need a tolerance.
- Generate `expected` by running the fixed code on your inputs in a scratch script, then read every one by hand. Expected values must follow from the symptom and the docstrings, not from what the fix happens to do.
- Write 8 to 25 cases. Include cases the buggy code already passes (they catch a "fix" that breaks working behaviour) and several distinct cases that exercise the bug.

## Ids

- snake_case, 3 to 48 characters: `[a-z][a-z0-9_]{2,47}`. The directory name is the id.
- Name the program's domain, not the bug, the fix, the difficulty or the split: `sales_summary`, not `csv_quote_bug` or `hard_parser`. Search-split ids appear in reports the overseer reads.
- Before creating the directory, check the name is free. Other authors are adding tasks at the same time; pick a name specific to your program (`library_late_fees`, not `fees`).

## What makes a good task

- **One root cause.** Fixing it may take an edit in more than one place, but there is one thing wrong.
- **The symptom is observable behaviour.** Say what was done, what was expected and what happened, the way a bug report would. One concrete example is fine, but write it yourself; never copy an input or output from `cases.json`. Don't name the file, function or line at fault, and don't describe the fix. Where the correct behaviour follows a public standard (RFC 4180, SemVer 2.0.0, ISO 8601, Python's own semantics), name it, so the agent can know what "correct" means.
- **Partial credit to start.** The shipped code must fail at least one case (the check enforces it). Aim for it to pass roughly a third to two thirds: then a fix that only patches the reported example still loses cases, and a fix that breaks working behaviour loses others.
- **Fair.** Every hidden case follows from the symptom plus the code's docstrings. A careful engineer who never saw `cases.json` should be able to score 1.0.
- **Realistic size.** 30 to 300 lines in one to four files. Enough code that finding the bug takes reading, not so much that it is mostly noise.
- **No unrelated planted bugs.** Code outside the bug should be correct and reasonably clean, so failures point at the bug.

### Difficulty

Rate a task by how often you expect the seed (Pi on `gpt-5-nano` with low reasoning effort) to fix it fully:

| difficulty | expected full fixes | typical shape |
|---|---|---|
| `easy` | most attempts (about 70-90%) | the bug is in the function the symptom points at; a local one-line fix |
| `medium` | about half (40-60%) | the cause sits in a helper, or the fix must also cover cases the symptom only implies |
| `hard` | few (10-30%) | the fix needs restructuring (a parser's precedence, a state machine), or several interacting places, and naive patches break other cases |

Every label in the suite is now measured, not guessed: it is the seed's mean reward on the task over the seed calibration of 2026-12-07 (two rounds, 3 to 9 trials per task, a trial that errored counting 0), mapped as mean reward >= 0.85 `easy`, 0.5 to < 0.85 `medium`, < 0.5 `hard`. That gives 14 easy, 23 medium and 13 hard of 50. The table above is the rubric for a new task until a calibration run measures it; a task with no measurement is labelled `hard`. Relabel from the next calibration the same way, then re-deal the splits (below) before any held-out score. The target stays a seed that lands near the middle of the band (P14), not at either end. Judge a new task's label against the tasks already in the suite as well as against the table: a one-line fix in the function the symptom names is easy even when it takes some thought.

## Splits

The suite has exactly 50 tasks: 30 search, 8 validation and 12 held-out, disjoint by id (P7). Splits are dealt from each task's `difficulty` and `theme`, never picked by hand, by the one procedure the three directory-per-task suites share. It is described in [`hive/suites/split_dealing.py`](../split_dealing.py), which also holds the sizes (`TARGET_SPLIT_SIZES`). In short, each split gets its proportional share of every difficulty, and every theme is spread over the splits as evenly as the counts allow. The two worked examples, `sales_summary` and `expression_evaluator`, are always dealt to search (`PINNED_TO_SEARCH` in `checks.py`), because the scripted dry-run seed in `harnesses/scripted-bug-fix/` names them.

After adding, replacing or relabelling a task (plan phase 2), deal again:

```bash
uv run python scripts/deal-suite-splits.py bug_fix          # prints the table and the moves
uv run python scripts/deal-suite-splits.py bug_fix --write  # rewrites the split lines
```

Dealing again can move other tasks, so do it before an experiment's first held-out score, never after. `check-suite-tasks.py bug_fix --splits` and `tests/test_suite_tasks.py` fail while any task's split differs from the deal.

### Themes

A task's `theme` says what kind of code holds the bug. The loader accepts only these (`THEMES` in `suite.py`); add one there and here if no theme fits.

| theme | the bug is in code that |
|---|---|
| `parsing` | reads input: CSV, command lines, expressions, settings files, phone numbers, page ranges |
| `output_encoding` | writes output: templates, JSON, Markdown tables, URLs, reports, message parts |
| `dates_times` | does calendar or clock arithmetic |
| `money_numbers` | handles amounts, rounding, statistics or units |
| `shared_state` | keeps state across calls or objects: sessions, counters, hooks, caches, aliased or mutable defaults |
| `ordering_boundaries` | sorts, breaks ties, pages, windows or checks a range boundary |

## What the checks do

`scripts/check-suite-tasks.py` copies your task into an empty tasks directory, loads it with the real suite (so other authors' tasks never affect your result) and then:

1. checks the format: the id, every `task.toml` key, `src/`, `fix/` and `cases.json`, and that nothing else is in the directory;
2. grades `src/` as shipped through the suite's real grader and requires a reward strictly below 1.0;
3. grades `src/` with `fix/` applied and requires exactly 1.0, and requires every file in `fix/` to replace a file in `src/` and differ from it;
4. searches every grade detail for hidden inputs and expected values (3 characters or longer) and fails if one appears.

Grading runs on the host here. In real runs the same grader runs in a separate no-network verifier container; the result is the same.

## The examples

`sales_summary` (medium: the bug is in a helper module, `parsing.py`, and the fix is to parse RFC 4180 CSV properly) and `expression_evaluator` (hard: the bug is the precedence of unary minus against `**`, and the fix restructures the parser) are complete tasks to copy from.
