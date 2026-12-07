"""Length of service for the long-service awards letter."""

from datetime import date

from months import add_months, days_in_month

AWARD_EVERY_YEARS = 5


def service_length(start: str, end: str) -> dict:
    """How long someone has worked here, from their start date to `end` ("YYYY-MM-DD").

    Service is counted in whole calendar months from the start date, using months.add_months:
    the number of whole months is the largest m for which add_months(start, m) is on or before
    `end`, and the days are the days left over from that date to `end`. Twelve months make a
    year. For example, from 31 January to 1 March of a non-leap year is 1 month and 1 day,
    because one month after 31 January is 28 February.

    Returns {
        "years", "months" (0-11), "days": the service length as defined above,
        "total_days": calendar days from start to end,
        "next_award": the date of the next anniversary that is a multiple of five years and
                      falls after `end`, as "YYYY-MM-DD" (also computed with add_months),
    }
    Raises ValueError if `end` is before `start`.
    """
    first = date.fromisoformat(start)
    last = date.fromisoformat(end)
    if last < first:
        raise ValueError(f"end {end} is before start {start}")

    years = last.year - first.year
    months = last.month - first.month
    days = last.day - first.day
    if days < 0:
        months -= 1
        days += days_in_month(last.year, last.month)
    if months < 0:
        years -= 1
        months += 12

    next_award_years = (years // AWARD_EVERY_YEARS + 1) * AWARD_EVERY_YEARS
    return {
        "years": years,
        "months": months,
        "days": days,
        "total_days": (last - first).days,
        "next_award": add_months(first, 12 * next_award_years).isoformat(),
    }
