def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def render_text_table(headers: list[str], rows: list[list]) -> str:
    full_rows = [list(row) + [None] * (len(headers) - len(row)) for row in rows]
    columns = [[row[index] for row in full_rows] for index in range(len(headers))]
    widths = []
    numeric = []
    for header, values in zip(headers, columns):
        widths.append(max([len(header)] + [len(_cell_text(value)) for value in values]))
        present = [value for value in values if value is not None]
        numeric.append(bool(present) and all(isinstance(value, (int, float)) for value in present))

    def line(texts: list[str]) -> str:
        cells = [
            text.rjust(width) if is_numeric else text.ljust(width)
            for text, width, is_numeric in zip(texts, widths, numeric)
        ]
        return " | ".join(cells).rstrip(" ")

    lines = [line(headers), "-+-".join("-" * width for width in widths)]
    lines.extend(line([_cell_text(value) for value in row]) for row in full_rows)
    return "\n".join(lines)
