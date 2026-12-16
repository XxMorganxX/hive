"""Date lists for the meetup club's recurring events ("every second Tuesday", "every fifth Friday")."""

from month_days import add_months, nth_weekday, parse_month

WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def meetup_dates(first_month: str, ordinal: int, weekday: str, count: int, every: int = 1) -> list[str]:
    """The dates of a monthly meetup series, as ISO dates ("2026-05-29"), earliest first.

    The series meets on the `ordinal`-th `weekday` of a month: ordinal 1 to 5 counts from the
    start of the month (1 is the first Friday, 5 the fifth), and -1 means the last one in the
    month. `weekday` is one of WEEKDAYS. The candidate months are `first_month` ("YYYY-MM") and
    then every `every`-th month after it (every=2 gives May, July, September, ...).

    This follows the iCalendar recurrence rules (RFC 5545, a monthly RRULE with BYDAY such as
    5FR and a COUNT): a candidate month that has no such day, such as a month with only four
    Fridays for a fifth-Friday series, is skipped, and the series moves on to the next
    candidate month. Skipped months are not meetings, so they don't count: the result always
    holds exactly `count` dates.

    Requires count >= 0, every >= 1 and ordinal in 1..5 or -1.
    """
    if weekday not in WEEKDAYS:
        raise ValueError(f"unknown weekday {weekday!r}")
    if ordinal not in (1, 2, 3, 4, 5, -1):
        raise ValueError("ordinal must be 1 to 5, or -1 for the last")
    if count < 0 or every < 1:
        raise ValueError("count must be at least 0 and every at least 1")
    year, month = parse_month(first_month)
    day_index = WEEKDAYS.index(weekday)
    dates = []
    step = 0
    while len(dates) < count:
        candidate_year, candidate_month = add_months(year, month, step * every)
        meeting = nth_weekday(candidate_year, candidate_month, ordinal, day_index)
        if meeting is not None:
            dates.append(meeting.isoformat())
        step += 1
    return dates
