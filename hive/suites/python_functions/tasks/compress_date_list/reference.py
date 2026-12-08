from datetime import date, timedelta

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def summarize_dates(dates: list[str]) -> str:
    days = sorted({date.fromisoformat(text) for text in dates})
    # Runs of consecutive days, never crossing from one year into the next.
    runs: list[list[date]] = []
    for day in days:
        if runs and runs[-1][1] + timedelta(days=1) == day and runs[-1][1].year == day.year:
            runs[-1][1] = day
        else:
            runs.append([day, day])
    # A run of exactly two days becomes two single-day items.
    items: list[tuple[date, date]] = []
    for first, last in runs:
        if (last - first).days == 1:
            items += [(first, first), (last, last)]
        else:
            items.append((first, last))
    parts: list[str] = []
    texts: list[str] = []
    previous_end = None
    for first, last in items:
        if previous_end is not None and previous_end.year != first.year:
            parts.append(f"{previous_end.year}: " + ", ".join(texts))
            texts, previous_end = [], None
        if previous_end is not None and previous_end.month == first.month:
            text = str(first.day)
        else:
            text = f"{MONTHS[first.month - 1]} {first.day}"
        if last != first:
            text += "-" + (str(last.day) if last.month == first.month else f"{MONTHS[last.month - 1]} {last.day}")
        texts.append(text)
        previous_end = last
    if texts:
        parts.append(f"{previous_end.year}: " + ", ".join(texts))
    return "; ".join(parts)
