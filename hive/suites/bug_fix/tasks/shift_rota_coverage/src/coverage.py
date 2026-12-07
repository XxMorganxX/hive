"""Daily coverage check for the care home's staff rota."""

from clock import MINUTES_PER_DAY, format_clock, parse_clock, shift_spans


def coverage_report(shifts: list[tuple[str, str, str]]) -> dict:
    """How well a daily rota covers the 24 hours of the day.

    `shifts` holds (name, start, end) for each shift, with start and end as "HH:MM". The rota
    repeats every day, so a shift that ends at or before its start runs past midnight into the
    next morning, which is the morning of the same rota day (see clock.shift_spans).

    Returns:
        {
            "covered_minutes": minutes of the day with at least one person on duty,
            "gaps": [["HH:MM", "HH:MM"], ...] each stretch of the day with nobody on duty, as
                    [start, end) in time order; the end of the day is written "24:00", and a
                    gap that runs up to midnight is not joined to one that starts at midnight,
            "peak_staff": the largest number of people on duty at the same minute,
        }
    A shift that ends at a minute does not overlap one that starts at that minute.
    """
    spans = [span for _, start, end in shifts for span in shift_spans(parse_clock(start), parse_clock(end))]

    on_duty = [0] * MINUTES_PER_DAY
    for span_start, span_end in spans:
        for minute in range(span_start, min(span_end, MINUTES_PER_DAY)):
            on_duty[minute] += 1

    gaps = []
    gap_start = None
    for minute, staff in enumerate(on_duty + [1]):  # the sentinel closes a gap at the end of the day
        if staff == 0 and gap_start is None:
            gap_start = minute
        elif staff > 0 and gap_start is not None:
            gaps.append([format_clock(gap_start), format_clock(minute)])
            gap_start = None

    return {
        "covered_minutes": sum(1 for staff in on_duty if staff > 0),
        "gaps": gaps,
        "peak_staff": max(on_duty),
    }
