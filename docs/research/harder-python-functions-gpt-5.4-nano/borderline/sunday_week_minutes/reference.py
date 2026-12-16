from datetime import date, datetime, timedelta


def week_label(day: date) -> str:
    # A week belongs to the year of its Saturday; week 1 is the one whose Saturday is January 1-7.
    saturday = day + timedelta(days=(5 - day.weekday()) % 7)
    return f"{saturday.year}-W{(saturday.timetuple().tm_yday - 1) // 7 + 1:02d}"


def sunday_week_minutes(sessions: list[list[str]]) -> list[list]:
    totals: dict[str, int] = {}
    for day, begin, finish in sessions:
        start = datetime.fromisoformat(f"{day}T{begin}")
        end = datetime.fromisoformat(f"{day}T{finish}")
        if end < start:
            end += timedelta(days=1)
        while start < end:
            # The next Sunday 00:00 strictly after `start`.
            next_week = datetime.combine(start.date() + timedelta(days=7 - (start.weekday() + 1) % 7), datetime.min.time())
            piece_end = min(end, next_week)
            label = week_label(start.date())
            totals[label] = totals.get(label, 0) + int((piece_end - start).total_seconds()) // 60
            start = piece_end
    return [[label, minutes] for label, minutes in sorted(totals.items())]
