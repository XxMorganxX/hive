"""Working-day calendar shared by the HR tools.

A working day is a Monday to Friday that is not an observed public holiday.

Holidays are given as the dates on which they fall. A holiday that falls on a
weekend is observed on a weekday instead: a Saturday holiday on the Friday
before it, a Sunday holiday on the Monday after it. Only the observed day is a
day off; the Saturday or Sunday itself was a day off anyway.
"""

from datetime import date, timedelta


def observed_holidays(holidays):
    """Return the set of observed holiday dates for ISO date strings ``holidays``."""
    observed = set()
    for text in holidays:
        day = date.fromisoformat(text)
        if day.weekday() == 5:
            day -= timedelta(days=1)
        elif day.weekday() == 6:
            day += timedelta(days=1)
        observed.add(day)
    return observed


def is_working_day(day, observed):
    """True when ``day`` is a weekday that is not in the ``observed`` set."""
    return day.weekday() < 5 and day not in observed


def next_working_day(day, observed):
    """The first working day on or after ``day``."""
    while not is_working_day(day, observed):
        day += timedelta(days=1)
    return day
