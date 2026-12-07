"""Weekly hour totals for payroll, built from the time-tracking log."""

from datetime import date

from weeks import iso_week, week_label

MINUTES_PER_HOUR = 60


def weekly_totals(entries: list[tuple[str, str, int]]) -> dict[str, dict[str, float]]:
    """Each employee's hours per ISO week.

    `entries` holds (employee, day, minutes) for each logged stretch of work, with day as an
    ISO 8601 date "YYYY-MM-DD" and minutes a positive integer. Entries are filed under the
    ISO 8601 week of their day (see weeks.iso_week), labelled like "2024-W09".

    Returns {employee: {week label: hours, ...}, ...}, with employees in name order, each
    employee's weeks in label order, and hours rounded to two decimal places.
    """
    minutes_by_week: dict[str, dict[str, int]] = {}
    for employee, day, minutes in entries:
        label = week_label(*iso_week(date.fromisoformat(day)))
        weeks = minutes_by_week.setdefault(employee, {})
        weeks[label] = weeks.get(label, 0) + minutes
    return {
        employee: {label: round(total / MINUTES_PER_HOUR, 2) for label, total in sorted(weeks.items())}
        for employee, weeks in sorted(minutes_by_week.items())
    }
