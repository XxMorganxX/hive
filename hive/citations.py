"""The justification check: a rationale must cite evidence that exists (tasks/harness2-adoptions.md §3).

Trusted controller code, run on the archived overseer workspace before any evaluation is paid
for. It is mechanical on purpose: no model judges relevance, which would add cost and variance
for a check that is only a floor (P2). That a cited path exists doesn't prove it matters, so
the check gives an audit trail and stops proposals that cite nothing; relevance stays the
selection rule's job.

A citation is a path starting with one of CITABLE_ROOTS, written from the workspace root, in the
rationale's `## Observed` section, with an optional line range (`:12`, `:12-30`, `#L12`,
`#L12-L30`). Other mentions of context files (`context/report.json`) are summaries, not
evidence, and are neither counted nor refused. The rationale is justified when it has at least
one citation and every citation, normalized, stays under a citable root and exists in the
workspace without leaving `context/` through a link. Paths can't contain whitespace; a file
whose name has a space can be cited by its directory.

The cited task ids are recorded too: the task directory right after `evidence/`, mapped back
to its task id, so analysis can spot edits that keep citing the same one or two tasks.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

# The overseer workspace layout a citation points into (§5.4): the incumbent's trials and
# the earlier attempts. A test checks it against the Claude Code overseer's own constants.
CITABLE_ROOTS = ("context/evidence", "context/attempts")
CONTEXT_DIR = "context"
EVIDENCE_DIR = "evidence"

_RULE_FILE = Path(__file__).with_name("citation_rule.md")

_OBSERVED_HEADING = re.compile(r"^(?P<hashes>#{1,6})[ \t]*Observed\b.*$", re.MULTILINE | re.IGNORECASE)
_ANY_HEADING = re.compile(r"^(?P<hashes>#{1,6})[ \t]", re.MULTILINE)
_ROOTS = "|".join(re.escape(root) for root in CITABLE_ROOTS)
# A path runs to whitespace or a quote or bracket; trailing sentence punctuation is dropped below.
_CITATION = re.compile(rf"(?<![\w./-])(?:{_ROOTS})/[^\s`'\"<>()\[\]{{}},;]*")
_LINE_RANGE = re.compile(r"(?::\d+(?:-\d+)?|#L\d+(?:-L?\d+)?)$")
_TRAILING_PUNCTUATION = ".:;,!?"


@dataclass(frozen=True)
class CitationCheck:
    justified: bool
    problem: str  # why it is unjustified; "" when justified
    citations: tuple[str, ...]  # as written (path plus any line range), valid ones only
    task_ids: tuple[str, ...]  # sorted, distinct


def describe_citation_rule() -> str:
    """The rule in plain words, for the overseer brief's selection rule."""
    return _RULE_FILE.read_text()


def check_citations(rationale: str, workspace: Path, task_ids_by_dirname: Mapping[str, str]) -> CitationCheck:
    """Check `rationale`'s citations against the files in `workspace` (an archived overseer workspace)."""
    observed = _observed_section(rationale)
    if observed is None:
        return _unjustified("the rationale has no '## Observed' section citing evidence")
    cited = [_strip_punctuation(match.group(0)) for match in _CITATION.finditer(observed)]
    cited = [citation for citation in dict.fromkeys(cited) if citation]
    if not cited:
        return _unjustified(
            f"the Observed section cites no evidence: name at least one path under {' or '.join(CITABLE_ROOTS)}/"
        )

    context = (workspace / CONTEXT_DIR).resolve()
    problems: list[str] = []
    task_ids: set[str] = set()
    for citation in cited:
        path = _LINE_RANGE.sub("", citation)
        normalized = posixpath.normpath(path)
        if not any(normalized == root or normalized.startswith(root + "/") for root in CITABLE_ROOTS):
            problems.append(f"{citation} leads outside {' and '.join(CITABLE_ROOTS)}")
            continue
        target = workspace / normalized
        if not target.exists():  # follows links, so a dangling one does not count
            problems.append(f"{citation} does not exist")
            continue
        if not target.resolve().is_relative_to(context):
            problems.append(f"{citation} leads outside context/ through a link")
            continue
        task_id = _task_id(normalized, task_ids_by_dirname)
        if task_id is not None:
            task_ids.add(task_id)
    if problems:
        return _unjustified("invalid evidence citations: " + "; ".join(problems))
    return CitationCheck(justified=True, problem="", citations=tuple(cited), task_ids=tuple(sorted(task_ids)))


def _observed_section(text: str) -> str | None:
    """The body of the first `Observed` heading, up to the next heading of the same or a higher level."""
    heading = _OBSERVED_HEADING.search(text)
    if heading is None:
        return None
    level = len(heading.group("hashes"))
    body = text[heading.end():]
    for following in _ANY_HEADING.finditer(body):
        if len(following.group("hashes")) <= level:
            return body[: following.start()]
    return body


def _strip_punctuation(citation: str) -> str:
    # "see context/evidence/q1/1/trace." ends a sentence; ":12" is a line range and stays.
    while citation and citation[-1] in _TRAILING_PUNCTUATION and not _LINE_RANGE.search(citation):
        citation = citation[:-1]
    return citation


def _task_id(normalized: str, task_ids_by_dirname: Mapping[str, str]) -> str | None:
    """The task a citation points into: the directory right after an `evidence/` part."""
    parts = normalized.split("/")
    for index, part in enumerate(parts[:-1]):
        if part == EVIDENCE_DIR and index > 0:
            return task_ids_by_dirname.get(parts[index + 1])
    return None


def _unjustified(problem: str) -> CitationCheck:
    return CitationCheck(justified=False, problem=problem, citations=(), task_ids=())
