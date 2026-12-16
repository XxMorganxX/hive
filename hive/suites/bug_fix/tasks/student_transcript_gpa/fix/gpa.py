"""The registrar's transcript summary: grade point average and credits."""

from fractions import Fraction

from terms import term_key

GRADE_POINTS = {
    "A+": Fraction(43, 10), "A": Fraction(4), "A-": Fraction(37, 10),
    "B+": Fraction(33, 10), "B": Fraction(3), "B-": Fraction(27, 10),
    "C+": Fraction(23, 10), "C": Fraction(2), "C-": Fraction(17, 10),
    "D+": Fraction(13, 10), "D": Fraction(1), "D-": Fraction(7, 10),
    "F": Fraction(0),
}
PASS_FAIL = {"S": True, "U": False}  # satisfactory earns the credits, unsatisfactory does not
WITHDRAWN = "W"


def _round_half_up(value: Fraction, places: int) -> str:
    """`value` (not negative) rounded to `places` decimals, an exact half rounded up, as text."""
    scale = 10 ** places
    scaled = (value * scale * 2 + 1) // 2
    whole, part = divmod(scaled, scale)
    return f"{whole}.{part:0{places}d}"


def _earns_credits(grade: str) -> bool:
    """Whether an attempt with this grade earns its credits: D- or better, or "S"."""
    if grade in PASS_FAIL:
        return PASS_FAIL[grade]
    return GRADE_POINTS[grade] > 0


def counted_attempts(records: list[dict]) -> list[dict]:
    """The attempts that count towards the summary.

    A withdrawal ("W") is not an attempt at all: it never counts, and it never stops another
    attempt at the same course from counting. When a student has taken the same course more
    than once, only the latest attempt counts: the one from the most recent term. Earlier
    attempts at that course count for nothing, neither grade points nor credits. A course is
    never taken twice in the same term.
    """
    latest: dict[str, dict] = {}
    for record in records:
        if record["grade"] == WITHDRAWN:
            continue
        current = latest.get(record["course"])
        if current is None or term_key(record["term"]) > term_key(current["term"]):
            latest[record["course"]] = record
    return [record for record in records if latest.get(record["course"]) is record]


def transcript_summary(records: list[dict]) -> dict:
    """Summarize a student's transcript.

    `records` lists every course attempt as {"course": "MATH 1910", "term": "2025FA",
    "credits": 4, "grade": "B+"}, in any order (the registrar's export is sorted by course
    code). A grade is a letter grade from GRADE_POINTS, "S" or "U" for a course taken
    pass/fail, or "W" for a withdrawal.

    Only the attempts that counted_attempts keeps are used:
    - "gpa": the credit-weighted mean of the grade points of the counted letter-graded attempts,
      rounded to two decimals with an exact half rounded up, as text such as "3.25"; None when
      there are none. Pass/fail attempts don't enter the GPA.
    - "gpa_credits": the credits of the counted letter-graded attempts.
    - "credits_earned": the credits of the counted attempts graded D- or better, or "S".
    - "terms": every term that appears in `records`, once each, in chronological order.
    """
    counted = counted_attempts(records)
    graded = [record for record in counted if record["grade"] in GRADE_POINTS]
    gpa_credits = sum(record["credits"] for record in graded)
    if gpa_credits:
        points = sum(GRADE_POINTS[record["grade"]] * record["credits"] for record in graded)
        gpa = _round_half_up(points / gpa_credits, 2)
    else:
        gpa = None
    earned = sum(record["credits"] for record in counted if _earns_credits(record["grade"]))
    return {
        "gpa": gpa,
        "gpa_credits": gpa_credits,
        "credits_earned": earned,
        "terms": sorted({record["term"] for record in records}, key=term_key),
    }
