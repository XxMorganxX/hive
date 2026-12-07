from datetime import date, datetime, time, timedelta

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"
WORKING_PERIODS = [(time(9, 0), time(12, 0)), (time(13, 0), time(17, 0))]
SATURDAY = 5


def business_minutes_between(start: str, end: str, holidays: list[str]) -> int:
    start_at = datetime.strptime(start, TIMESTAMP_FORMAT)
    end_at = datetime.strptime(end, TIMESTAMP_FORMAT)
    if end_at <= start_at:
        return 0
    days_off = {date.fromisoformat(holiday) for holiday in holidays}
    total = 0
    day = start_at.date()
    while day <= end_at.date():
        if day.weekday() < SATURDAY and day not in days_off:
            for period_start, period_end in WORKING_PERIODS:
                overlap_start = max(start_at, datetime.combine(day, period_start))
                overlap_end = min(end_at, datetime.combine(day, period_end))
                if overlap_end > overlap_start:
                    total += int((overlap_end - overlap_start).total_seconds()) // 60
        day += timedelta(days=1)
    return total
