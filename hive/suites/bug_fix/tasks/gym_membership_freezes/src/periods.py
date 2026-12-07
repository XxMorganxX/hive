"""Freeze periods on a membership: inclusive runs of whole days."""

from datetime import date


def parse_period(first: str, last: str) -> list[date]:
    """[first day, last day] for a period written as two ISO dates ("2026-03-14"), both included."""
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    if end < start:
        raise ValueError(f"a period cannot end before it starts: {first} to {last}")
    return [start, end]


def merge_periods(periods: list[list[date]]) -> list[list[date]]:
    """Join periods that overlap or touch into single periods.

    `periods` must be sorted by first day. Two periods touch when one starts the day after the
    other ends; they are joined, so 1-5 March and 6-9 March become 1-9 March. A period inside
    another adds nothing. The result is sorted by first day and no two of its periods overlap
    or touch.
    """
    merged: list[list[date]] = []
    for first, last in periods:
        if merged and first.toordinal() <= merged[-1][1].toordinal() + 1:
            # The joined period ends at whichever of the two ends is later.
            merged[-1][1] = max(merged[-1][1], last)
        else:
            merged.append([first, last])
    return merged
