from datetime import date, timedelta


def weekly_recurrence_dates(start: str, weekdays: list[int], interval_weeks: int, count: int, skip: list[str]) -> list[str]:
    start_date = date.fromisoformat(start)
    cancelled = set(skip)
    days = sorted(set(weekdays))
    week_monday = start_date - timedelta(days=start_date.weekday())
    occurrences: list[str] = []
    while len(occurrences) < count:
        for weekday in days:
            day = week_monday + timedelta(days=weekday)
            if day >= start_date and day.isoformat() not in cancelled and len(occurrences) < count:
                occurrences.append(day.isoformat())
        week_monday += timedelta(weeks=interval_weeks)
    return occurrences
