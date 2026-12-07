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
    if week < 1:
        # Before week 1: the day belongs to the last week of the previous year.
        return day.year - 1, _weeks_in_year(day.year - 1)
    if week > _weeks_in_year(day.year):
        # Past this year's last week: the day belongs to week 1 of the next year.
        return day.year + 1, 1
    return day.year, week


def _weeks_in_year(year: int) -> int:
    # December 28 is always in the year's last ISO week.
    december_28 = date(year, 12, 28)
    return (december_28.timetuple().tm_yday - december_28.isoweekday() + 10) // DAYS_PER_WEEK


def week_label(year: int, week: int) -> str:
    """The ISO 8601 week label, such as "2024-W09"."""
    return f"{year}-W{week:02d}"
