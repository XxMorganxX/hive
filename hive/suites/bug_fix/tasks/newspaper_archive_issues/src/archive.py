"""Issue numbers for the newspaper archive's reading-room lookup."""

from dates import day_number, parse_date


def issue_numbers(first_issue: str, dates: list[str]) -> dict:
    """The issue number printed on the paper for each date in `dates`.

    The paper was published every day, weekends and holidays included, starting with issue 1 on
    `first_issue`. Dates are "YYYY-MM-DD" on the Gregorian calendar.

    Returns {"issues": {date: issue number, or None if the date is before the first issue},
             "span_days": days from the earliest to the latest date asked for, 0 if fewer than two}
    with the dates as keys exactly as given. Raises ValueError if any date is not a real date.
    """
    start = day_number(*parse_date(first_issue))
    issues: dict[str, int | None] = {}
    numbers = []
    for text in dates:
        number = day_number(*parse_date(text))
        numbers.append(number)
        issues[text] = number - start + 1 if number >= start else None
    span = max(numbers) - min(numbers) if len(numbers) >= 2 else 0
    return {"issues": issues, "span_days": span}
