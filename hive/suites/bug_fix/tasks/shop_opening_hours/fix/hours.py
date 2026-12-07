"""Reading a shop's opening hours, as written on its listing."""

from days import DAYS, parse_days


def parse_time(text: str) -> int:
    """Minutes after midnight for an "HH:MM" time between 00:00 and 24:00."""
    hours, _, minutes = text.partition(":")
    value = int(hours) * 60 + int(minutes)
    if not 0 <= value <= 24 * 60 or len(minutes) != 2:
        raise ValueError(f"bad time {text!r}")
    return value


def expand_rule(rule: str) -> list[tuple[str, int | None, int | None]]:
    """Everything one rule says, as (day, start, end) entries.

    A rule is a day selector (see days.parse_days), a space, and either "off" or a
    comma-separated list of time ranges "HH:MM-HH:MM", each ending later on the same day
    than it starts. There is one entry for every time range on every day the rule names,
    with start and end in minutes after midnight; a rule that says "off" gives one entry
    (day, None, None) for each day it names.
    """
    selector, _, times = rule.strip().partition(" ")
    days = parse_days(selector)
    times = times.strip()
    if times == "off":
        return [(day, None, None) for day in days]
    entries = []
    for time_range in times.split(","):
        start_text, _, end_text = time_range.strip().partition("-")
        start, end = parse_time(start_text), parse_time(end_text)
        if end <= start:
            raise ValueError(f"time range {time_range!r} ends before it starts")
        entries.extend((day, start, end) for day in days)
    return entries


def format_minutes(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def weekly_hours(spec: str) -> dict:
    """A shop's opening hours for each day of the week.

    `spec` is a list of rules separated by ";" (see expand_rule), for example
    "Mo-Fr 09:00-12:30,13:30-18:00; Sa 10:00-16:00; Su off". Blank rules are ignored.
    Rules are read left to right, and each rule sets the complete opening hours of every
    day it names: whatever earlier rules said about those days no longer applies, and the
    day is open exactly during that rule's time ranges (or closed, for "off"). Days that
    no rule names are closed.

    Returns:
        {
            "days": {day: ["HH:MM-HH:MM", ...] ordered by start time, for each day
                     Monday to Sunday; an empty list for a closed day},
            "open_minutes": total minutes open in the week,
        }
    """
    week: dict[str, list[tuple[int, int]]] = {day: [] for day in DAYS}
    for rule in spec.split(";"):
        if not rule.strip():
            continue
        entries = expand_rule(rule)
        for day, _, _ in entries:
            week[day] = []
        for day, start, end in entries:
            if start is not None:
                week[day].append((start, end))
    return {
        "days": {
            day: [f"{format_minutes(start)}-{format_minutes(end)}" for start, end in sorted(week[day])]
            for day in DAYS
        },
        "open_minutes": sum(end - start for ranges in week.values() for start, end in ranges),
    }
