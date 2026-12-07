"""Times of day on the rota, as "HH:MM" text and as minutes after midnight."""

MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 24 * MINUTES_PER_HOUR


def parse_clock(text: str) -> int:
    """Minutes after midnight for a time written "HH:MM" on the 24-hour clock, "00:00" to "23:59"."""
    hours, minutes = (int(part) for part in text.strip().split(":"))
    if not (0 <= hours < 24 and 0 <= minutes < MINUTES_PER_HOUR):
        raise ValueError(f"not a time of day: {text!r}")
    return hours * MINUTES_PER_HOUR + minutes


def format_clock(minutes: int) -> str:
    """Minutes after midnight written as "HH:MM"; the end of the day, MINUTES_PER_DAY, is "24:00"."""
    return f"{minutes // MINUTES_PER_HOUR:02d}:{minutes % MINUTES_PER_HOUR:02d}"


def shift_spans(start: int, end: int) -> list[tuple[int, int]]:
    """The parts of the rota day that a shift from `start` to `end` covers, as half-open spans.

    Times are minutes after midnight and the rota day is [0, MINUTES_PER_DAY). The rota repeats
    every day, so a shift whose end is at or before its start runs past midnight: it covers
    from its start to the end of the day and from the start of the day to its end. A shift
    whose end equals its start lasts the full 24 hours. Empty spans are left out.
    """
    if end <= start:
        # Wrap around midnight: the part after midnight belongs to the start of the rota day.
        spans = [(start, MINUTES_PER_DAY), (0, end)]
        return [(span_start, span_end) for span_start, span_end in spans if span_end > span_start]
    return [(start, end)]
