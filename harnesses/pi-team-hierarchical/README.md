# pi-team-hierarchical

Fixed experiment arm `fixed:hierarchical` (tasks/pi-team-topologies.md §4). Pre-registered: committed before its first scored run; any change is a new seed directory with a logged reason (D14).

**Shape.** Depth 2, sequential. `main` is the director (read-only: `read`, `ls`, `grep`, `find`). It delegates to `lead`, which delegates to `coder` (edits) and `tester` (runs tests, writes no code). One task per delegate call and one helper working at a time (`max_fanout = max_concurrent = 1`); a helper waiting on its own helper gives its running slot back, so the chain never deadlocks.

**Why this design.** It mirrors a human chain of command: the director owns the goal and the acceptance criteria, the lead owns the plan, and the coder and tester each own one kind of work. Separating the tester from the coder means verification is done by an agent that did not write the change. Two fix rounds at the lead and one re-delegation at the director bound the coordination cost.

**Prompts.** Short and task-agnostic, because the same team runs on `bug_fix`, `python_functions` and `workspace_questions`. No `SYSTEM.md`: every agent sits on Pi's stock prompt; `APPEND_SYSTEM.md` holds the director's rules and `agents/<role>.md` each role's (D10).
