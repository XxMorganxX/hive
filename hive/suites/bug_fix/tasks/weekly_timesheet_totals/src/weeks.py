"""ISO 8601 week numbers for the timesheet system."""

from datetime import date

DAYS_PER_WEEK = 7


def iso_week(day: date) -> tuple[int, int]:
    """The ISO 8601 week-numbering year and week number of `day`, e.g. (2024, 9).

    ISO weeks start on Monday, and week 1 of a year is the week that contains its first
    Thursday. So the first days of January can fall in the last week (52 or 53) of the year
    before, and the last days of December can fall in week 1 of the year after.
    """
    day_of_year = day.timetuple().tm_yday
    # The usual ordinal-date formula for ISO week numbers.
    week = (day_of_year - day.isoweekday() + 10) // DAYS_PER_WEEK
    return day.year, week


def week_label(year: int, week: int) -> str:
    """The ISO 8601 week label, such as "2024-W09"."""
    return f"{year}-W{week:02d}"
