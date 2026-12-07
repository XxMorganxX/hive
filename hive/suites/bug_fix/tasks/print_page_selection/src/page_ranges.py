"""Page ranges for print jobs.

A range is a (first, last) pair of page numbers and holds every page from first to
last, both included: (4, 6) is pages 4, 5 and 6, and (7, 7) is page 7 alone.
"""

Range = tuple[int, int]


def parse_ranges(text: str) -> list[Range]:
    """Ranges written like "1-4, 7, 10-12": comma-separated, each a page or first-last.

    Spaces around items are ignored, and an empty or blank text has no ranges.
    """
    ranges = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        first_text, _, last_text = item.partition("-")
        first = int(first_text)
        last = int(last_text) if last_text else first
        if first < 1 or last < first:
            raise ValueError(f"not a page range: {item!r}")
        ranges.append((first, last))
    return ranges


def normalize(ranges: list[Range]) -> list[Range]:
    """The same pages as sorted ranges that neither overlap nor touch.

    Ranges that overlap, or that touch with no page between them (4-6 and 7-9),
    become one range.
    """
    merged: list[Range] = []
    for first, last in sorted(ranges):
        if merged and first <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        elif first < last:
            merged.append((first, last))
    return merged


def subtract(ranges: list[Range], removed: list[Range]) -> list[Range]:
    """The pages of `ranges` that are in none of the `removed` ranges, normalized."""
    remaining = normalize(ranges)
    for cut_first, cut_last in removed:
        pieces = []
        for first, last in remaining:
            if cut_last < first or last < cut_first:
                pieces.append((first, last))
                continue
            if first < cut_first:
                pieces.append((first, cut_first))
            if cut_last < last:
                pieces.append((cut_last, last))
        remaining = normalize(pieces)
    return remaining


def format_ranges(ranges: list[Range]) -> str:
    """Ranges in the written form: "1-3,7,9-10" (no spaces, single pages alone)."""
    return ",".join(str(first) if first == last else f"{first}-{last}" for first, last in ranges)
