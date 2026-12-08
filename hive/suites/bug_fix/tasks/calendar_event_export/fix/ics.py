"""Exports one event as an iCalendar VEVENT block (RFC 5545)."""

from textvalues import escape_text

LINE_LIMIT = 75  # octets per physical line, line break excluded (RFC 5545 section 3.1)


def fold(line: str) -> list[str]:
    """Split one content line into physical lines of at most LINE_LIMIT octets of UTF-8.

    The first physical line holds as many whole characters as fit in LINE_LIMIT octets.
    Every later one starts with a single space, which counts toward its LINE_LIMIT octets,
    followed by as many whole characters as fit in the rest. A character's UTF-8 bytes are
    never split across physical lines. A line that fits is returned as it is.
    """
    physical = []
    current, room = "", LINE_LIMIT
    for char in line:
        size = len(char.encode("utf-8"))
        if size > room:
            physical.append(current)
            current, room = " ", LINE_LIMIT - 1
        current += char
        room -= size
    physical.append(current)
    return physical


def export_event(event: dict) -> str:
    """The event as a VEVENT block, every physical line ending in CRLF.

    event: {"uid": str, "summary": str} plus optional "location" and "description" strings.
    Properties come in the order UID, SUMMARY, LOCATION, DESCRIPTION; a missing optional one
    is left out. SUMMARY, LOCATION and DESCRIPTION are TEXT values (see escape_text); the
    UID is written as given. Each content line is folded (see fold).
    """
    content = [f"UID:{event['uid']}", f"SUMMARY:{escape_text(event['summary'])}"]
    for name in ("location", "description"):
        if name in event:
            content.append(f"{name.upper()}:{escape_text(event[name])}")
    lines = ["BEGIN:VEVENT"]
    for line in content:
        lines.extend(fold(line))
    lines.append("END:VEVENT")
    return "".join(line + "\r\n" for line in lines)
