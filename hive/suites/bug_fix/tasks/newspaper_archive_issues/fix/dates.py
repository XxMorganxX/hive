"""Calendar arithmetic for the archive, on the Gregorian calendar.

The archive's records start in 1800, so dates are counted as day numbers from 1 January 1800
(day 0) rather than with the datetime module, matching the numbering printed in the old index.
"""

EPOCH_YEAR = 1800
MONTH_LENGTHS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def is_leap_year(year: int) -> bool:
    """Whether `year` has a 29 February under the Gregorian calendar.

    A year is a leap year if it is divisible by 4, except that years divisible by 100 are not,
    except that years divisible by 400 are (so 1900 is not a leap year and 2000 is).
    """
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year: int, month: int) -> int:
    if month == 2 and is_leap_year(year):
        return 29
    return MONTH_LENGTHS[month - 1]


def parse_date(text: str) -> tuple[int, int, int]:
    """(year, month, day) from "YYYY-MM-DD"; ValueError if it is malformed or not a real date."""
    parts = text.strip().split("-")
    if len(parts) != 3 or [len(part) for part in parts] != [4, 2, 2] or not all(p.isdigit() for p in parts):
        raise ValueError(f"not a YYYY-MM-DD date: {text!r}")
    year, month, day = (int(part) for part in parts)
    if year < EPOCH_YEAR:
        raise ValueError(f"the archive starts in {EPOCH_YEAR}: {text!r}")
    if not 1 <= month <= 12 or not 1 <= day <= days_in_month(year, month):
        raise ValueError(f"no such date: {text!r}")
    return year, month, day


def day_number(year: int, month: int, day: int) -> int:
    """Days since 1 January 1800, which is day 0."""
    days = sum(366 if is_leap_year(y) else 365 for y in range(EPOCH_YEAR, year))
    days += sum(days_in_month(year, m) for m in range(1, month))
    return days + day - 1
