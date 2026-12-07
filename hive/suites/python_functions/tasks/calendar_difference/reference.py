import calendar
from datetime import date


def shift_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


def calendar_difference(start: str, end: str) -> list[int]:
    start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
    # An upper bound on the month count; step down until the shifted date is not past the end.
    months = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)
    while shift_months(start_date, months) > end_date:
        months -= 1
    days = (end_date - shift_months(start_date, months)).days
    return [months // 12, months % 12, days]
