"""Academic terms.

A term is written as a four-digit year followed by a season code: "2025SP" (spring), "2025SU"
(summer) or "2025FA" (fall). Within a year the terms run spring, then summer, then fall, so
"2025FA" comes after "2025SU", which comes after "2025SP", and every 2025 term comes before
"2026SP".
"""

SEASONS = {"SP": 1, "SU": 2, "FA": 3}


def term_key(term: str) -> tuple[int, int]:
    """A sort key that puts terms in chronological order."""
    year, season = term[:4], term[4:]
    if not year.isdigit() or season not in SEASONS:
        raise ValueError(f"not a term: {term!r}")
    return int(year), SEASONS[season]
