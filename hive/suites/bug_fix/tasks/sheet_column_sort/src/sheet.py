"""The "sort column" command of the team's lightweight spreadsheet."""

from cells import BLANK, KIND_NAMES, cell_kind, sort_key


def sort_column(values: list, descending: bool = False) -> dict:
    """Sort one column's cells the way the spreadsheet's sort command does.

    Ascending order is: numbers from smallest to largest, then text from A to Z ignoring case,
    then booleans (False, then True), then blank cells. Descending order reverses the numbers,
    the text and the booleans (so booleans come first and numbers last) but still puts blank
    cells at the end. Cells that compare equal keep their original order in either direction.
    See cells.py for what counts as each kind of cell.

    Returns {"sorted": the cells in their new order,
             "counts": {"number": n, "text": n, "boolean": n, "blank": n}}.
    """
    blanks = [value for value in values if cell_kind(value) == BLANK]
    filled = [value for value in values if cell_kind(value) != BLANK]
    filled.sort(key=sort_key, reverse=descending)
    counts = {name: 0 for name in KIND_NAMES.values()}
    for value in values:
        counts[KIND_NAMES[cell_kind(value)]] += 1
    return {"sorted": filled + blanks, "counts": counts}
