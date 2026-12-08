- `context/attempts/<name>/`: children proposed in recent generations, promoted and rejected,
  each with what it did. `attempt.json` says which generation it came from, whether it was
  kept, and why. `diff.patch` is the change against its parent, `report.json` is its results,
  `parent_report.json` is its parent's results, and `evidence/` holds its raw traces and
  working directories (each `trial_dir` in its `report.json` is relative to its `evidence/`).
  The parent and the child ran on the same tasks, with the same model and the same number
  of trials. When `attempt.json` says `parent_is_the_incumbent`, the parent's traces are the
  ones in `context/evidence/`.
  An attempt's files can be cited in `RATIONALE.md` like any other evidence
  (`context/attempts/<name>/evidence/<task>/<n>/...`).
  Only attempts listed under `context/attempts/` can be cited: older generations' attempts are
  not copied in (their `attempt_dir` in `context/history.json` is null) and are summarized there only.
