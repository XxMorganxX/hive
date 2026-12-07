# Authoring a workspace_questions task

A task is one directory under `hive/suites/workspace_questions/tasks/`. Adding a task means creating that directory and nothing else: no registry entry, no test edit, no other file changes.

Check it with:

```bash
uv run python scripts/check-suite-tasks.py workspace_questions <task-id>
```

It must print `ok    workspace_questions/<task-id>` and exit 0. The test suite runs the same checks on every task (`tests/test_suite_tasks.py`).

## Directory format

```
tasks/<task-id>/
  task.toml      the task's settings and accepted answers (below)
  files/         the fixture tree, exactly as the agent's working directory starts
  reference.py   computes the answer from the fixtures alone
```

Nothing else may sit in the task directory: keep fixture generators and notes in your own scratch space. `.DS_Store` and `__pycache__/` are ignored wherever they appear.

### task.toml

```toml
id = "incident_error_count"   # must equal the directory name
split = "search"              # "search" while authoring; dealt by the procedure under Splits
difficulty = "medium"         # "easy" | "medium" | "hard" (rubric below)
theme = "logs"                # one of the themes under Splits
question = "How many ERROR lines did the payments service log during the incident window defined in the incident review notes?"
answers = ["29"]              # every accepted spelling; compared after normalization
numeric = true                # true: compare as numbers; false: compare as normalized text
```

Unknown keys are rejected, so a typo such as `answer` fails the check. A long question can use `"""` with `\` at line ends.

Answers are graded exactly as in `exact_answer` (the rules are in `hive/suites/answer_grading_rules.md`): the last line starting with `ANSWER:` is read, then trimmed of quotes, backticks, asterisks and one trailing period, lowercased and whitespace-collapsed. A numeric answer must be a plain number and matches within a relative `1e-6`. So:

- for a text answer, list each spelling a correct agent might reasonably give (`["Ember", "Ember team"]` only if both are right), and make the question name the form: "as written in `directory/teams.json`", "as `YYYY-MM-DD`", "the host name only";
- for a number, say in the question how to round ("round down to a whole number of GiB", "to two decimal places") and which unit to use. Never rely on the tolerance to absorb rounding.

### files/

- Any tree of text files: logs, CSV, JSON, JSONL, TOML, INI and YAML configs, markdown or plain-text notes. Subdirectories are fine and are written into the workdir at the same paths.
- At least `MIN_FIXTURE_FILES` (2) files; aim for 4 to 12.
- At most `MAX_FIXTURE_BYTES` (256,000) bytes of UTF-8 in all. The ceiling is enforced at load time. Some files should be long enough that the agent has to search or filter rather than read everything (a log of a few thousand lines is typical), but stay well under the ceiling.
- UTF-8 text only, no symbolic links, no binary files.
- Generate long files with a script that uses a fixed random seed, then read through the result. Ship the files, not the script.

### reference.py

A standard-library script that computes the answer from the fixtures and prints it as its last line of output. The check runs it as `python -I reference.py` with the working directory set to a fresh copy of `files/`, which is all it can see. It may hard-code which files and fields matter (that is your knowledge as the author), but every value it uses must come from the files: never print a constant. If the fixtures change, the reference must still give the right answer. It is used only by the checks; agents and the overseer never see it.

## Ids

- snake_case, 3 to 48 characters: `[a-z][a-z0-9_]{2,47}`. The directory name is the id.
- Name the question's subject, not its answer, its trick, its difficulty or its split: `upload_quota_overage`, not `svc_accounts_excluded` or `hard_quota`. Search-split ids appear in reports the overseer reads.
- Before creating the directory, check the name is free. Other authors are adding tasks at the same time; pick a specific name (`nightly_backup_failures`, not `backups`).

## What makes a good task

- **The answer needs at least two files combined.** Typically: a note or config defines the rule (a time window, a unit, an exclusion, a renamed entity, a mapping from name to identifier), and a data file is filtered, counted, summed or looked up under that rule.
- **The question doesn't say where to look.** It names the concept ("the incident window defined in the review notes"), not the file path or field name, unless that is part of the required answer form.
- **The rules are written down.** Every rule the answer depends on is stated in some file in the workspace, in plain words. A careful reader of all the files gets the answer; nobody needs outside knowledge.
- **Natural traps, not tricks.** Good tasks have the mistakes real data invites: a rotated log split across two files, a boundary event exactly at the window's end, records from the next month in this month's file, GiB versus GB, a deactivated user who still counts, a service account that doesn't. Check that each likely shortcut gives a different answer from the correct one; otherwise the trap tests nothing.
- **Distractors.** Include files or records that look relevant and aren't (another service's errors, last month's usage).
- **No giveaways.** The answer must not be written in the fixtures where a search would find it (a note that states the total). Make sure it is not trivially in the question.
- **One answer.** Ties, ambiguous wording or two defensible readings make the task noise. If a reviewer could argue for a second answer, tighten the question or the notes.

### Difficulty

Rate a task by how often you expect the seed (Pi on `gpt-5-nano` with low reasoning effort) to answer it correctly:

| difficulty | expected correct | typical shape |
|---|---|---|
| `easy` | most attempts (about 70-90%) | two files, one lookup and one count; no traps beyond reading both |
| `medium` | about half (40-60%) | three or more files, one rule from a note or config that changes the computation, one boundary or split-file trap |
| `hard` | few (10-30%) | several rules from different files that interact, multiple traps, and an aggregate over many records |

The suite holds 50 tasks: 15 easy, 20 medium and 15 hard, so the seed lands near the middle (P14). Phase 2 of `tasks/eval-sets-and-first-climb.md` checks that against a real run; if the seed lands outside 30-70%, tasks are swapped (never the grader) and the splits are dealt again (see Splits).

## Splits

The suite has exactly 50 tasks: 30 search, 8 validation and 12 held-out, disjoint by id (P7). Splits are dealt from each task's `difficulty` and `theme`, never picked by hand, by the one procedure the three directory-per-task suites share. It is described in [`hive/suites/split_dealing.py`](../split_dealing.py), which also holds the sizes (`TARGET_SPLIT_SIZES`). In short, each split gets its proportional share of every difficulty, and every theme is spread over the splits as evenly as the counts allow. `incident_error_count` and `upload_quota_overage` are always dealt to search (`PINNED_TO_SEARCH` in `checks.py`), because the scripted dry-run seed in `harnesses/scripted-workspace-questions/` names them.

After adding, replacing or relabelling a task (plan phase 2), deal again:

```bash
uv run python scripts/deal-suite-splits.py workspace_questions          # prints the table and the moves
uv run python scripts/deal-suite-splits.py workspace_questions --write  # rewrites the split lines
```

Dealing again can move other tasks, so do it before an experiment's first held-out score, never after. `check-suite-tasks.py workspace_questions --splits` and `tests/test_suite_tasks.py` fail while any task's split differs from the deal.

### Themes

A task's `theme` says what its workspace is. The loader accepts only these (`THEMES` in `suite.py`); add one there and here if no theme fits.

| theme | the workspace is |
|---|---|
| `logs` | application, access, job or sensor logs, with a config or note that defines what to count |
| `config` | layered configuration files and the rules for merging them |
| `code` | a source tree, a lock file or a package index, read statically |
| `finance` | billing, payroll or cost records with rates, currencies or tariffs |
| `records` | other business tables (orders, schedules, rosters, results) joined under rules in a note |

## What the checks do

`scripts/check-suite-tasks.py` copies your task into an empty tasks directory, loads it with the real suite (so other authors' tasks never affect your result) and then:

1. checks the format: the id, every `task.toml` key, the answers, the fixture count and size, and that nothing else is in the directory;
2. runs `reference.py` on a copy of the fixtures and grades `ANSWER: <its output>` through the suite's real grader, which must give exactly 1.0;
3. grades a wrong answer, which must give 0, and searches its grade detail for every accepted answer;
4. grades a reply with no answer line, which must give 0.

## The examples

`incident_error_count` (medium: a window from a deploy log, a service's log tag from a config, and a count across a rotated log) and `upload_quota_overage` (hard: quotas from an INI file, users and teams from CSV and JSON, and three policy rules from two notes) are complete tasks to copy from.
