"""Month arithmetic for the meetup calendar (Gregorian calendar)."""

from datetime import date, timedelta


def parse_month(text: str) -> tuple[int, int]:
    """("YYYY-MM") -> (year, month)."""
    year_text, month_text = text.split("-")
    year, month = int(year_text), int(month_text)
    if not 1 <= month <= 12:
        raise ValueError(f"no such month: {text!r}")
    return year, month


def add_months(year: int, month: int, months: int) -> tuple[int, int]:
    """The (year, month) that lies `months` months after (year, month)."""
    index = year * 12 + (month - 1) + months
    return index // 12, index % 12 + 1


def days_in_month(year: int, month: int) -> int:
    next_year, next_month = add_months(year, month, 1)
    return (date(next_year, next_month, 1) - date(year, month, 1)).days


def nth_weekday(year: int, month: int, ordinal: int, weekday: int) -> date | None:
    """The `ordinal`-th day of the month falling on `weekday` (0 is Monday, 6 is Sunday).

    ordinal 1 to 5 counts from the start of the month and -1 is the last such day. Returns
    None when the month has no such day (a month has four or five of each weekday).
    """
    if ordinal == -1:
        last = date(year, month, days_in_month(year, month))
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    first_match = first + timedelta(days=(weekday - first.weekday()) % 7)
    match = first_match + timedelta(weeks=ordinal - 1)
    return match if match.month == month else None
