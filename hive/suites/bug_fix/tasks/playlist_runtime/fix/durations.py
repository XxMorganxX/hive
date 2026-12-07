"""Track lengths: reading them from text and writing totals back out."""

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 60 * SECONDS_PER_MINUTE


def parse_duration(text: str) -> int:
    """The number of seconds in a track length written as M:SS or H:MM:SS.

    "3:07" is three minutes and seven seconds, "12:00" is twelve minutes and "1:02:45" is one
    hour, two minutes and 45 seconds. Surrounding whitespace is ignored. Anything else, such as
    a bare number or four parts, raises ValueError.
    """
    parts = [int(part) for part in text.strip().split(":")]
    if not 2 <= len(parts) <= 3:
        raise ValueError(f"not a track length: {text!r}")
    while len(parts) < 3:
        parts.insert(0, 0)  # a missing part is the hours, at the front
    hours, minutes, seconds = parts
    return hours * SECONDS_PER_HOUR + minutes * SECONDS_PER_MINUTE + seconds


def format_duration(seconds: int) -> str:
    """A number of seconds written as H:MM:SS, e.g. 3725 as "1:02:05" and 59 as "0:00:59"."""
    hours, rest = divmod(seconds, SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, SECONDS_PER_MINUTE)
    return f"{hours}:{minutes:02d}:{seconds:02d}"
