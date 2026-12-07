"""Month arithmetic on calendar dates."""

import calendar
from datetime import date


def last_day_of_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def add_months(day: date, months: int) -> date:
    """The date `months` calendar months after `day` (before it, if `months` is negative).

    The day of the month is kept when the target month has it; otherwise the result is the
    target month's last day. So 15 January plus one month is 15 February, and 31 January plus
    one month is 28 February, or 29 February in a leap year.
    """
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, last_day_of_month(year, month)))
