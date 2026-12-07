"""Normalized exact-match grading of an `ANSWER: <x>` line, shared by every suite that grades one.

exact_answer and workspace_questions both ask the agent to end with an answer line and grade it
the same way, so the parsing, normalization and comparison live here once (P2: one grader to
get right, not two that drift). The overseer-facing statement of these rules lives beside this
module in answer_grading_rules.md, and each suite's DESCRIPTION.md pulls it in through
`ANSWER_GRADING_RULES_PLACEHOLDER`, so the rules the overseer reads are the rules this code runs.

Grader feedback reports what the agent said, never what was expected, because the overseer
reads it (P2, P10).
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from hive.contracts import Grade

GRADING_RULES_FILE = Path(__file__).resolve().parent / "answer_grading_rules.md"
# A line of its own in a suite's DESCRIPTION.md, replaced by the contents of GRADING_RULES_FILE.
ANSWER_GRADING_RULES_PLACEHOLDER = "{answer_grading_rules}"

NUMERIC_RELATIVE_TOLERANCE = 1e-6
# Long free-form answers would bloat every report the overseer reads; the prefix is enough evidence.
MAX_DETAIL_ANSWER_CHARS = 200
NO_ANSWER_DETAIL = 'no "ANSWER:" line found'

# The marker must open the line, behind nothing but markdown (heading, quote, list,
# bold/italic, code) and whitespace. Anchoring it means a later line of prose that
# merely says "my answer: ..." cannot replace the real answer line. Markup glued to
# the colon ("**ANSWER:**", "_ANSWER:_") is consumed as part of the marker.
_ANSWER_MARKER = re.compile(r"^[\s#>*_`-]*answer[\s*_`]*:[*_`]*", re.IGNORECASE)
# Whitespace is not listed: str.strip() removes all Unicode whitespace, so a no-break
# space between wrappers cannot shield them the way an ASCII-only list would.
_WRAPPER_CHARS = "\"'`*“”‘’"
# Python's float() also accepts "1_000", "inf" and "nan"; a strict pattern keeps
# "a plain decimal number" meaning the same thing in the grader and in the rules text.
_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?")
# Commas are only removed when they sit in correct thousands positions, so "1,5" is not 15.
_THOUSANDS_GROUPED = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?")


@dataclass(frozen=True)
class AnswerKey:
    """The accepted answers of one task, already normalized, and whether to compare as numbers."""

    accepted: tuple[str, ...]
    numeric: bool


def _strip_whitespace_and_wrappers(text: str) -> str:
    """Peel whitespace and wrapper characters in turn until neither end changes."""
    # One pass is not enough when they interleave, e.g. "** `x` **".
    while True:
        stripped = text.strip().strip(_WRAPPER_CHARS)
        if stripped == text:
            return text
        text = stripped


def normalize_answer(text: str) -> str:
    """Canonical comparison form, applied identically to agent output and accepted answers."""
    text = _strip_whitespace_and_wrappers(text)
    if text.endswith("."):
        text = text[:-1]
    # Strip again so both "**x**." and "**x.**" reduce to "x".
    text = _strip_whitespace_and_wrappers(text)
    return " ".join(text.lower().split())


def parse_number(normalized: str) -> float | None:
    """The value of a plain decimal number, or None when the text is anything else."""
    if _THOUSANDS_GROUPED.fullmatch(normalized):
        normalized = normalized.replace(",", "")
    if not _PLAIN_NUMBER.fullmatch(normalized):
        return None
    value = float(normalized)
    return value if math.isfinite(value) else None


def extract_answer(final_text: str) -> str | None:
    """Text after the marker on the last line that opens with one; None when no line does."""
    for line in reversed(final_text.splitlines()):
        marker = _ANSWER_MARKER.match(line)
        if marker:
            return line[marker.end() :]
    return None


def answer_key(answers: object, numeric: object) -> AnswerKey:
    """Validate a task's `answers` and `numeric` fields; ValueError says which rule failed."""
    if not isinstance(numeric, bool):
        raise ValueError("'numeric' must be true or false")
    if not isinstance(answers, list) or not answers:
        raise ValueError("'answers' must be a non-empty list")
    if not all(isinstance(answer, str) and normalize_answer(answer) for answer in answers):
        raise ValueError("'answers' must all be non-empty strings")
    accepted = tuple(normalize_answer(answer) for answer in answers)
    if numeric and any(parse_number(answer) is None for answer in accepted):
        raise ValueError("every answer of a numeric task must be a plain number")
    return AnswerKey(accepted=accepted, numeric=numeric)


def _numbers_match(given: float, expected: float) -> bool:
    return abs(given - expected) <= NUMERIC_RELATIVE_TOLERANCE * max(1.0, abs(expected))


def is_correct(normalized: str, key: AnswerKey) -> bool:
    if not key.numeric:
        return normalized in key.accepted
    given = parse_number(normalized)
    if given is None:
        return False
    return any(_numbers_match(given, parse_number(answer)) for answer in key.accepted)


def grade_answer_line(final_text: str, key: AnswerKey) -> Grade:
    """1.0 when the last answer line matches an accepted answer, else 0.0; the detail echoes the agent."""
    raw_answer = extract_answer(final_text)
    if raw_answer is None:
        return Grade(reward=0.0, detail=NO_ANSWER_DETAIL)
    normalized = normalize_answer(raw_answer)
    correct = is_correct(normalized, key)
    shown = normalized
    if len(shown) > MAX_DETAIL_ANSWER_CHARS:
        shown = shown[:MAX_DETAIL_ANSWER_CHARS] + "..."
    verdict = "correct" if correct else "incorrect"
    return Grade(reward=1.0 if correct else 0.0, detail=f'parsed answer "{shown}": {verdict}')


def expand_grading_rules(description: str, source: Path) -> str:
    """A DESCRIPTION.md with its rules placeholder replaced by the shared rules text."""
    if description.count(ANSWER_GRADING_RULES_PLACEHOLDER) != 1:
        raise ValueError(f"{source} must contain {ANSWER_GRADING_RULES_PLACEHOLDER} exactly once")
    rules = GRADING_RULES_FILE.read_text(encoding="utf-8").strip()
    return description.replace(ANSWER_GRADING_RULES_PLACEHOLDER, rules)


def wrong_answers(key: AnswerKey, candidates: Sequence[str]) -> list[str]:
    """The candidates that are graded incorrect and share no text with an accepted answer.

    Used by the authoring checks to build an answer that must score 0 and whose grade detail
    can then be searched for the accepted answers without matching the submission itself.
    """
    chosen = []
    for candidate in candidates:
        normalized = normalize_answer(candidate)
        overlaps = any(answer in normalized or normalized in answer for answer in key.accepted)
        if not overlaps and not is_correct(normalized, key):
            chosen.append(candidate)
    return chosen
