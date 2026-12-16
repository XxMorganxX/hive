# pi-team-peer

Fixed experiment arm `fixed:peer` (tasks/pi-team-topologies.md §4). Pre-registered: committed before its first scored run; any change is a new seed directory with a logged reason (D14).

**Shape.** Concurrent peers, message edges only. `main`, `critic` and `tester` start on the task at once and talk through `send_message` / `read_messages` (every pair is connected). `max_concurrent = max_agents_total = 2`: exactly the two standing peers.

**Why this design.** Peers are equal in role: none hands work to another. Only `main` edits, so three agents never fight over files. The critic reviews the change as it forms; the tester writes adversarial checks outside the workdir (`/tmp/hive-team/`), so its scratch files never reach the graded workspace. Waiting in `read_messages` happens inside the tool and costs no model turns.

**Honest limitation.** Peers are equal in role, not in who decides when to stop: `main` ends the run and only its answer is scored. Peers still running 15 s after main ends are recorded `terminated_by_entry_end`.

**Prompts.** Short and task-agnostic, because the same team runs on `bug_fix`, `python_functions` and `workspace_questions`. No `SYSTEM.md`: every agent sits on Pi's stock prompt; `APPEND_SYSTEM.md` holds main's rules and `agents/<role>.md` each peer's (D10).
