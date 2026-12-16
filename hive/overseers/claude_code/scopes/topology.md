Your remit this generation is the harness's **topology**: which agents exist, what each one
is for, who delegates to whom, how much work fans out at once, and how results come back
and are combined. Look in the traces for failures that a different division of labor would
prevent, for example one agent losing track of a long task, work that should have been
checked by a second agent, or delegated work whose result was lost or ignored.

Make your one change in that area, using the topology valves in `context/valves.md`. If the
evidence shows no topology problem worth fixing, make the smallest topology change the
evidence best supports, and say in `RATIONALE.md` why the evidence for it is weak. Another
proposal this generation covers prompts, tools, skills and extensions, so leave those to it.

**For a Pi candidate** this scope owns `team.toml` (roles, edges, limits) and the set of role
files: adding a role's `agents/<role>.md` (write it a short starter prompt) or removing one.
Rewriting an existing role file, or any other file, belongs to the other proposal: a change
outside these paths is rejected as `out_of_scope` and never scored. Evidence worth citing: a
trial's `team_summary.json` and `team/` logs, helper traces under `children/`, the `team`
block and per-agent cost (`by_agent`) in the reports, refused delegations, helpers stopped by
the turn or time limit, truncated results, a high coordination share, and idle peers. Adding
the first `team.toml` turns a single agent into a team: cite evidence that one agent can't do
the job alone (it ran out of context, skipped verification, or mixed concerns). Every extra
agent costs tokens, and the gain must beat the noise.
