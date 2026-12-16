# pi-team-manager-worker

Fixed experiment arm `fixed:manager-worker` (tasks/pi-team-topologies.md §4). Pre-registered: committed before its first scored run; any change is a new seed directory with a logged reason (D14).

**Shape.** Depth 1, parallel. `main` is the manager: it reads, plans and checks, but has no `edit` or `write`, so every change goes through a `worker`. Up to three workers run at once (`max_fanout = max_concurrent = 3`); a `checker` runs the tests and never edits.

**Why this design.** It is the classic orchestrator pattern: one agent holds the whole task in view while workers each hold a small piece. Taking the manager's edit tools away makes the arm a real delegation arm rather than a single agent that sometimes delegates. Workers get disjoint files because parallel workers share one workdir (no per-worker worktrees in v1). A single-file task becomes one worker, the honest degenerate case. One corrective round caps the coordination cost.

**Prompts.** Short and task-agnostic, because the same team runs on `bug_fix`, `python_functions` and `workspace_questions`. No `SYSTEM.md`: every agent sits on Pi's stock prompt; `APPEND_SYSTEM.md` holds the manager's rules and `agents/<role>.md` each role's (D10).
