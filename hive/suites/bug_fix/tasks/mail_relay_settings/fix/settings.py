"""Reading the mail relay's settings file, a small INI dialect.

- Lines end with "\\n"; a "\\r" at the end of a line is ignored.
- Blank lines, and lines whose first non-blank character is "#" or ";", are comments.
- "[name]" starts a section; spaces around the line and inside the brackets around the
  name are ignored. Settings before the first header belong to the section "".
- "key = value" is a setting. The key is the text before the first "=", trimmed and
  lowercased, and must not be empty.
- Inline comments: outside a quoted value, a "#" or ";" right after a space or tab
  starts a comment that runs to the end of the line. Without a space or tab before it,
  as in "color=#fff" or "a=x#y", it is part of the value.
- A value whose first non-blank character is a double quote is quoted. Its value is the
  text up to the closing double quote, kept exactly, spaces, "#" and ";" included.
  Inside it, \\" stands for " and \\\\ for \\; any other backslash is kept as it is.
  After the closing quote only spaces, tabs or an inline comment may follow.
- An unquoted value is trimmed of spaces and tabs; quotes inside it are ordinary.
- A later setting of a key replaces an earlier one in the same section; a section
  header that repeats continues that section.
- Any other line is invalid: one with no "=" that is not a header, an empty key, a
  header with an empty name, an unterminated quoted value, or text after a closing
  quote. An invalid line is skipped and its line number (1-based) is reported.
"""

COMMENT_MARKERS = "#;"
BLANKS = " \t"


def _end_of_quoted_value(text: str, start: int) -> int:
    """The index just past the closing quote of the quoted value whose opening quote is
    at start, or len(text) if it is unterminated. Escapes are read as _parse_value does."""
    index = start + 1
    while index < len(text):
        if text[index] == "\\" and index + 1 < len(text) and text[index + 1] in '"\\':
            index += 2
            continue
        if text[index] == '"':
            return index + 1
        index += 1
    return len(text)


def _strip_inline_comment(text: str) -> str:
    """Remove an inline comment from the text after a setting's "="."""
    # A "#" or ";" inside a quoted value is data, so the search starts after the quotes.
    start = len(text) - len(text.lstrip(BLANKS))
    if text.startswith('"', start):
        start = _end_of_quoted_value(text, start)
    else:
        start = 0
    for index in range(start, len(text)):
        if text[index] in COMMENT_MARKERS and index > 0 and text[index - 1] in BLANKS:
            return text[:index]
    return text


def _parse_value(text: str) -> str:
    """Turn the text after "=", comment removed, into the setting's value.

    Raises ValueError for an unterminated quoted value or text after the closing quote.
    """
    text = text.strip(BLANKS)
    if not text.startswith('"'):
        return text
    characters = []
    index = 1
    while index < len(text):
        character = text[index]
        if character == "\\" and index + 1 < len(text) and text[index + 1] in '"\\':
            characters.append(text[index + 1])
            index += 2
            continue
        if character == '"':
            if text[index + 1:].strip(BLANKS):
                raise ValueError("text after the closing quote")
            return "".join(characters)
        characters.append(character)
        index += 1
    raise ValueError("unterminated quoted value")


def parse_settings(text: str) -> dict:
    """Parse a settings file.

    Returns {"sections": {section: {key: value}}, "errors": [line numbers]}. Sections are
    listed in the order they first appear, including the "" section if it has settings
    and a section whose header has no settings under it (as an empty dict). Keys keep
    the order they were first set in. Error line numbers are in increasing order.
    """
    sections: dict[str, dict[str, str]] = {}
    errors: list[int] = []
    current = ""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.removesuffix("\r")
        stripped = line.strip(BLANKS)
        if not stripped or stripped[0] in COMMENT_MARKERS:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip(BLANKS)
            if not name:
                errors.append(number)
                continue
            current = name
            sections.setdefault(current, {})
            continue
        key, equals, raw_value = line.partition("=")
        key = key.strip(BLANKS).lower()
        if not equals or not key:
            errors.append(number)
            continue
        try:
            value = _parse_value(_strip_inline_comment(raw_value))
        except ValueError:
            errors.append(number)
            continue
        sections.setdefault(current, {})[key] = value
    return {"sections": sections, "errors": errors}
