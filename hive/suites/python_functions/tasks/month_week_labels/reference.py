from datetime import date, timedelta


def month_week_labels(dates: list[str], week_start: int) -> list[str]:
    """Label each date with the month and week number its week belongs to."""
    labels = []
    for text in dates:
        day = date.fromisoformat(text)
        first_of_week = day - timedelta(days=(day.weekday() - week_start) % 7)
        fourth_of_week = first_of_week + timedelta(days=3)
        week_number = (fourth_of_week.day - 1) // 7 + 1
        labels.append(f"{fourth_of_week.year:04d}-{fourth_of_week.month:02d}-W{week_number}")
    return labels
