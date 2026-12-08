# Improve an agent harness (generation $generation)

You are improving an agent harness. An agent built from this harness runs a suite of
tasks, and the suite grades every run. Your job is to propose one change to the harness
that should raise its score on tasks like these, including tasks you have not seen.

The model behind the agent is fixed for this experiment. It is not part of the harness,
and you cannot change it. Improve the harness around it.

## The current candidate

This is `candidate/candidate.toml`, the manifest of the harness you are editing:

```toml
$candidate_toml
```

The rest of the harness lives in the other files under `candidate/`.

## The evaluation metric: $metric_name

$metric_description

## The evaluation suite

$suite_description

${remit_section}## How your proposal will be judged

$selection_rule

## Evidence in this workspace

Your working directory is the whole workspace. Only read and write inside this directory:
everything you need is here, and any file access outside it is refused.

Everything under `context/` is read-only evidence. Read what you need:

- `context/valves.md`: every part of the harness you may edit, and how. Read this first.
- `context/report.json`: the current candidate's results on the search split, per task and per trial.
- `context/evidence/`: the raw trace and the final working directory of every one of those trials.
  Each trial's `trial_dir` in the report is a path relative to `context/evidence/`. Paths that
  led outside this workspace are shown as `<outside the workspace>/<file name>`.
- `context/history.json`: earlier generations: what was tried, how it scored, and whether it was kept.
  Each entry's `attempt_dir` is where that child's files are in this workspace, or null when they
  are not here; such a generation is summarized in the history only, and its files cannot be cited.
$attempts_context- `context/suite.md`, `context/metric.md`, `context/selection_rule.md`: the sections above, as files.
$extensions_section
## What to do

1. Read `context/report.json` and find the tasks that failed or errored.
2. For those tasks, read the raw traces and working directories in `context/evidence/` and
   diagnose the root cause. Look for a pattern shared across tasks, not a one-off.
${attempts_step}3. Check `context/history.json` so you do not repeat a change that was already tried and rejected.
4. Make ONE isolated change to files under `candidate/` that fixes that root cause and should
   generalize to unseen tasks of the same kind.

Rules:

- Weigh the trials of one task as one distribution, not as separate examples. A defect seen
  in 1 of a task's trials is not a pattern; a change aimed at it is fitting to one sample.
- Never hard-code task ids, questions, answers or test inputs into the harness.
- Never edit anything outside `candidate/`, apart from writing `RATIONALE.md` below.
  Any other edit is refused.
- Keep the `agent` field in `candidate/candidate.toml` exactly as it is, and keep the manifest valid TOML.
- Do not edit `candidate/lineage.json`.

## Finish with RATIONALE.md

Write `RATIONALE.md` in the workspace root (next to `candidate/`, not inside it) with exactly
these three headed parts:

```markdown
## Observed
What the evidence showed, with the failure pattern and how many tasks it affected. Cite the
evidence for each pattern: the path of a trace, outcome or working-directory file that shows
it, written from the workspace root, optionally with a line range, for example
`context/evidence/<task>/<n>/trace/<file>:40-52`.

## Changed
The one change you made, and which files it touched.

## Why it should transfer
Why this change should help on unseen tasks of the same kind, not only on these ones.
```
