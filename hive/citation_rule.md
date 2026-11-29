**Evidence citations.** The `## Observed` part of `RATIONALE.md` must cite the evidence
behind each failure pattern it claims: at least one path to a file or directory under
`context/evidence/` or `context/attempts/`, written from the workspace root, optionally
with a line range (`:40-52`). Every cited path must exist. A proposal whose Observed part
cites no evidence, or cites a path that does not exist or leads outside `context/`, is
rejected before it is scored.
