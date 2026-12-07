"""Rendering rows as a Markdown table (GitHub-flavoured) with aligned columns.

The tables go into release notes that people read as plain text as well as rendered,
so every column is padded to one width and the "|" separators line up on every line.
"""

MIN_WIDTH = 3


def _cell_text(value) -> str:
    """The text a cell shows before escaping: None is empty, anything else is str(value)."""
    return "" if value is None else str(value)


def escape_cell(text: str) -> str:
    """Make text safe inside one table cell.

    A "|" would end the cell, so it is written as "\\|". A line break would end the
    row, so each one ("\\r\\n", "\\n" or "\\r") is written as "<br>".
    """
    text = text.replace("|", "\\|")
    return text.replace("\r\n", "<br>").replace("\n", "<br>").replace("\r", "<br>")


def _pad(text: str, width: int, alignment: str) -> str:
    return text.rjust(width) if alignment == "right" else text.ljust(width)


def _separator(width: int, alignment: str) -> str:
    if alignment == "right":
        return "-" * (width - 1) + ":"
    return "-" * width


def render_table(headers: list, rows: list[list], align: list[str] | None = None) -> str:
    """Render headers and rows as a Markdown table and return it as one string.

    Each cell shows its value as text (None as empty), escaped with escape_cell. A
    column's width is the length, in characters, of its longest escaped cell, header
    included, and at least MIN_WIDTH. Every cell is padded with spaces to its column's
    width: on the right in a "left" column (the default), on the left in a "right"
    column. align, if given, holds "left" or "right" for each column.

    Each line is "| " + the cells joined by " | " + " |". The second line holds a run
    of dashes as wide as each column, ending in ":" for a "right" column. A row with
    fewer cells than headers is filled with empty cells. Lines are joined with "\\n",
    with no newline at the end.
    """
    columns = len(headers)
    alignments = list(align) if align is not None else ["left"] * columns
    # Escape before measuring: escaping changes a cell's length, and the padding must
    # fit the text that is actually written.
    text_rows = [[escape_cell(_cell_text(value)) for value in headers]]
    for row in rows:
        cells = [escape_cell(_cell_text(value)) for value in row]
        text_rows.append(cells + [""] * (columns - len(cells)))

    widths = [MIN_WIDTH] * columns
    for cells in text_rows:
        for index, cell in enumerate(cells):
            widths[index] = max(widths[index], len(cell))

    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cells) + " |"

    padded = [
        [_pad(cell, widths[index], alignments[index]) for index, cell in enumerate(cells)]
        for cells in text_rows
    ]
    separator = [_separator(widths[index], alignments[index]) for index in range(columns)]
    return "\n".join([line(padded[0]), line(separator)] + [line(cells) for cells in padded[1:]])
