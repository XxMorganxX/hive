Your remit this generation is how **a single agent** works: its prompts, its tools and their
descriptions, its skills, and its extensions. Look in the traces for failures inside one
agent's own run, for example a missed instruction, a wrong or wasted tool call, a required
step it skipped, or a format it got wrong.

Make your one change in that area, using the valves in `context/valves.md`. Leave the
topology (which agents exist and how they delegate) as it is: another proposal this
generation covers it.

**For a Pi candidate with a team**, you may rewrite the body of an existing `agents/<role>.md`
(that helper's prompt). Leave `team.toml` alone, and don't add or remove role files: those
belong to the topology proposal, and a change to them is rejected as `out_of_scope` and never
scored.
