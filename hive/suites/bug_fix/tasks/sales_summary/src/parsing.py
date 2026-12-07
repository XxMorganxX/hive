"""Reading the order export into a header and rows of fields."""


def _fields(line: str) -> list[str]:
    # Exports from the old till wrapped some values in quotes; drop them.
    return [field.strip('"') for field in line.split(",")]


def parse_export(text: str) -> tuple[list[str], list[list[str]]]:
    """Split an export into its header (column names) and its data rows.

    Blank lines are dropped. An empty export has an empty header and no rows.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return [], []
    header = [name.strip() for name in _fields(lines[0])]
    return header, [_fields(line) for line in lines[1:]]
