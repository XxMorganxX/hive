"""Calendar-month arithmetic."""

import calendar
from datetime import date


def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def add_months(day: date, months: int) -> date:
    """The date `months` calendar months after `day`.

    The day of the month is kept when the target month has it; otherwise the result is the
    target month's last day: 31 January plus one month is 28 February (29 in a leap year), and
    29 February 2024 plus twelve months is 28 February 2025.
    """
    index = day.year * 12 + (day.month - 1) + months
    year, month_index = divmod(index, 12)
    month = month_index + 1
    return date(year, month, min(day.day, days_in_month(year, month)))
