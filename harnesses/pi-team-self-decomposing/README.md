# pi-team-self-decomposing

Fixed experiment arm `fixed:self-decomposing` (tasks/pi-team-topologies.md §4; §6.3's contrast arm). Pre-registered: committed before its first scored run; any change is a new seed directory with a logged reason (D14).

**Shape.** `main` (read, bash, edit, write) may delegate to `general`, a role with the same tools whose only instruction is the task text it receives; `general` may delegate to itself. `max_depth = 2`, `max_fanout = 4`, `max_concurrent = 3`, `max_agents_total = 8`. A `general` at depth 2 runs without `delegate`.

**Why this design.** It is the contrast to the hand-designed teams: no fixed roles, the agent decides whether and how to split. It sits closest to the single-agent seed (main keeps its edit tools), so a gap between them measures what optional self-delegation adds. Helpers own disjoint files because they share one workdir.

**Prompts.** Short and task-agnostic, because the same team runs on `bug_fix`, `python_functions` and `workspace_questions`. No `SYSTEM.md`: every agent sits on Pi's stock prompt; `APPEND_SYSTEM.md` holds main's rules and `agents/general.md` the helper's (D10).
