# pi-team-manager-worker-strict

Refined experiment arm `fixed:manager-worker-strict`, a week 6–7 refinement of `pi-team-manager-worker`. Committed before its first scored run; any change is a new seed directory (D14).

**What changed, and only this.** The manager loses `bash`. Its tools are `read`, `ls`, `grep` and `find`. Step 5 of its rules no longer names `git diff`, which it can't run. `team.toml` and the worker and checker prompts are byte-identical to the parent's (pinned by `tests/test_experiments.py`).

**Why.** In the team smoke on 2026-12-08 (`experience/_smoke/pi-bug-fix-team-manager-worker/eval-20261208-041318`), the parent's manager had no `edit` or `write`, but in 3 of 8 trials it spawned no worker. It rewrote files itself through shell heredocs, `applypatch`, perl and python one-liners. gpt-5-nano mangled them, and all 3 trials ended in a SyntaxError and scored 0. Taking edit tools away did not enforce the role while `bash` could still write files. See `tasks/research-oversight.md`.

**What it tests.** Whether closing that loophole makes the team delegate every change, and whether that helps reward, at what cost and latency. The checker still runs the tests, so the team keeps a way to execute code.
