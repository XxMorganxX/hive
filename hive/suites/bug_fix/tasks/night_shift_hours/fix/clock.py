"""Clock helpers for the payroll export.

Payroll does not use calendar days. A *business day* runs from 06:00 until
06:00 the next morning and is named after the calendar date on which it
starts: 2026-03-06 05:59 belongs to business day 2026-03-05, and
2026-03-06 06:00 starts business day 2026-03-06.
"""

from datetime import datetime, timedelta

DAY_START_HOUR = 6


def parse_stamp(text):
    """Parse 'YYYY-MM-DD HH:MM' into a naive datetime."""
    return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")


def business_date(moment):
    """The business day (a date) that `moment` falls in."""
    return (moment - timedelta(hours=DAY_START_HOUR)).date()


def next_day_boundary(moment):
    """The first business-day boundary strictly after `moment`."""
    day = business_date(moment) + timedelta(days=1)
    return datetime(day.year, day.month, day.day, DAY_START_HOUR)


def split_by_day(start, end):
    """Cut the interval [start, end) at every business-day boundary.

    Yields (piece_start, piece_end) pairs, in order, that together cover the
    interval exactly; no piece crosses a boundary.
    """
    cursor = start
    while cursor < end:
        boundary = next_day_boundary(cursor)
        piece_end = min(boundary, end)
        yield cursor, piece_end
        cursor = piece_end
