# Authoring a python_functions task

A task is one directory under `hive/suites/python_functions/tasks/`. Adding a task means creating that directory and nothing else: no registry entry, no test edit, no other file changes.

Check it with:

```bash
uv run python scripts/check-suite-tasks.py python_functions <task-id>
```

It must print `ok    python_functions/<task-id>` and exit 0. The test suite runs the same checks on every task (`tests/test_suite_tasks.py`).

## Directory format

```
tasks/<task-id>/
  task.toml      the task's settings and the function's specification (below)
  stub.py        the signature and docstring; the body raises NotImplementedError
  cases.json     the hidden test cases
  reference.py   a correct implementation
```

Nothing else may sit in the task directory: keep scratch scripts elsewhere. `__pycache__/` and `.DS_Store` are ignored.

### task.toml

```toml
id = "merge_intervals"        # must equal the directory name
split = "search"              # "search" while authoring; dealt by the procedure under "Splits"
difficulty = "medium"         # "easy" | "medium" | "hard" (rubric below); required for every new task
theme = "dates_intervals"     # one of the themes under "Splits"; required
function = "merge_intervals"  # the function the agent implements and the cases call
description = """
`merge_intervals(intervals: list[list[int]]) -> list[list[int]]` merges overlapping closed intervals.

The full specification: inputs, output type, ordering, and every edge case the cases test.
"""
```

Unknown keys are rejected, so a typo such as `dificulty` fails the check. Inside `"""`, end a line with `\` to join it to the next. The description is the agent's whole specification; it is rendered into `instruction_template.md`.

### stub.py

The function's signature with type hints and a one-line docstring, and a body that is exactly `raise NotImplementedError`. The agent's workdir starts with this file as `solution.py`. The check requires the stub to score 0 by raising `NotImplementedError`.

### reference.py

A correct, standard-library implementation of the same function. It is graded as `solution.py` and must score exactly 1.0. It is used only by the checks.

### cases.json

```json
[
  {"args": [[[1, 3], [2, 6], [8, 10]]], "kwargs": {}, "expected": [[1, 6], [8, 10]]},
  {"args": [], "kwargs": {"intervals": []}, "expected": []}
]
```

- Each case calls `function(*args, **kwargs)`; `kwargs` may be omitted.
- A case passes when the return value, after a JSON round trip, equals `expected` exactly. Tuples become lists, dict keys become strings, sets can't be returned at all, and `True`/`1` are different. Floats compare exactly: avoid float results unless the specification pins them down (rounding to a stated number of places).
- Generate `expected` by running `reference.py` in a scratch script, then read every value by hand against the description.
- Write 8 to 25 cases, covering every rule and edge case the description states. Don't test anything it doesn't state.

## Ids

- snake_case, 3 to 48 characters: `[a-z][a-z0-9_]{2,47}`. The directory name is the id, and is usually the function name.
- Name what the function does, never its difficulty or split. Search-split ids appear in reports the overseer reads.
- Before creating the directory, check the name is free; other authors are adding tasks at the same time.

## What makes a good task

- **Precise.** The description fixes the output for every input the cases use: types, ordering, ties, empty inputs, case sensitivity, Unicode. Ambiguity turns the task into noise.
- **Edge cases that matter.** The interesting part is the rule that is easy to miss (closed intervals touching at a point, ties broken alphabetically, a subtractive numeral). State it in the description; let the cases check it.
- **Small.** 5 to 60 lines in the reference. Standard library only. No I/O, randomness or clock.
- **Hidden cases stay hidden.** Examples in the description are fine, but don't copy inputs or outputs from `cases.json` into it.

### Difficulty

Rate a task by how often you expect the seed (Pi on `gpt-5-nano` with low reasoning effort) to pass every case:

| difficulty | expected full passes | typical shape |
|---|---|---|
| `easy` | most attempts (about 70-90%) | a direct translation of the description, one or two edge cases |
| `medium` | about half (40-60%) | several rules that interact (sort, then tie-break, then truncate), or an edge case that a first draft usually gets wrong |
| `hard` | few (10-30%) | a small algorithm with many edge cases (a parser, an interval or calendar computation, a stable multi-key ordering), where testing before finishing is what gets it right |

Every label in the suite is now measured, not guessed: it is the seed's mean reward on the task over the seed calibration of 2026-12-07 (two rounds, 3 to 9 trials per task, a trial that errored counting 0), mapped as mean reward >= 0.85 `easy`, 0.5 to < 0.85 `medium`, < 0.5 `hard`. That gives 15 easy, 24 medium and 11 hard of 50. The table above is the rubric for a new task until a calibration run measures it; a task with no measurement is labelled `hard`. Relabel from the next calibration the same way, then re-deal the splits (below) before any held-out score. The target stays a seed that lands near the middle of the band (P14), not at either end. Rate a new task against its neighbours as well as the table: a classic with one stated twist (`merge_intervals`, `is_balanced`) is easy, and a task whose obvious standard-library shortcut is subtly wrong for the stated rules (`glob_to_regex` versus `fnmatch.translate` and `re.escape`) is hard.

## Splits

The suite has exactly 50 tasks: 30 search, 8 validation and 12 held-out, disjoint by id (P7). Splits are dealt from each task's `difficulty` and `theme`, never picked by hand, by the one procedure the three directory-per-task suites share. It is described in [`hive/suites/split_dealing.py`](../split_dealing.py), which also holds the sizes (`TARGET_SPLIT_SIZES`). In short, each split gets its proportional share of every difficulty, and every theme is spread over the splits as evenly as the counts allow. `roman_to_int`, `slugify`, `day_of_year` and `run_length_encode` are always dealt to search (`PINNED_TO_SEARCH` in `checks.py`), because the scripted dry-run seed in `harnesses/scripted-python-functions/` names them.

After adding, replacing or relabelling a task (plan phase 2), deal again:

```bash
uv run python scripts/deal-suite-splits.py python_functions          # prints the table and the moves
uv run python scripts/deal-suite-splits.py python_functions --write  # rewrites the split lines
```

Dealing again can move other tasks, so do it before an experiment's first held-out score, never after. `check-suite-tasks.py python_functions --splits` and `tests/test_suite_tasks.py` fail while any task's split differs from the deal.

### Themes

A task's `theme` says what it exercises. The loader accepts only these (`THEMES` in `suite.py`); add one there and here if no theme fits.

| theme | the task |
|---|---|
| `text` | transforms or lays out text: slugs, escaping, wrapping, tables, diffs |
| `parsing` | reads a structured string into a value: durations, query strings, addresses, versions, ranges, expressions |
| `escapes_patterns` | handles escape sequences, quoting, variable and brace expansion, wildcards or bracket balance |
| `numbers_money` | converts or rounds numbers, or splits and counts money |
| `dates_intervals` | does calendar arithmetic, business hours, recurrences or interval merging |
| `nested_data` | flattens, merges, diffs, looks up or pivots nested dictionaries and records |
| `graphs_grids` | searches a graph or grid: components, bipartition, ordering, shortest paths, matrix transforms |
| `rule_simulation` | steps through a stated rule set: a state machine, a stack machine, a cache, a scheduler, an order book, a card game |

Two tasks that are near-duplicates of each other (the same contract over a slightly different rule) don't belong in the suite at all: one would sit in search and the other in held-out, and held-out would stop being unseen. For that reason `compare_versions` (a subset of `compare_semver`) and `simulate_lru_cache` (the same contract as `simulate_lfu_cache`) were dropped.

## What the checks do

`scripts/check-suite-tasks.py` copies your task into an empty tasks directory, loads it with the real suite (so other authors' tasks never affect your result) and then:

1. checks the format: the id, every `task.toml` key (including `difficulty`), the stub, the reference and `cases.json`, and that nothing else is in the directory;
2. grades `reference.py` through the suite's real grader and requires exactly 1.0;
3. grades the untouched stub and requires 0, with `NotImplementedError` as the failure;
4. searches both grade details for hidden inputs and expected values (3 characters or longer) and fails if one appears.
