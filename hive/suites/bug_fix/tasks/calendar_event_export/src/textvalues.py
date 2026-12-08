"""Escaping of iCalendar TEXT property values (RFC 5545 section 3.3.11)."""


def escape_text(value: str) -> str:
    """Backslash, semicolon and comma are escaped with a backslash, and a line break
    (\\n, \\r\\n or \\r) becomes the two characters backslash and "n"."""
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return value.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")
