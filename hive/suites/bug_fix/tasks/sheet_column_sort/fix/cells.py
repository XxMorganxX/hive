"""What kind of value a spreadsheet cell holds, and how cells of each kind compare."""

NUMBER, TEXT, BOOLEAN, BLANK = 0, 1, 2, 3
KIND_NAMES = {NUMBER: "number", TEXT: "text", BOOLEAN: "boolean", BLANK: "blank"}


def cell_kind(value) -> int:
    """NUMBER for an int or float, BOOLEAN for True or False, TEXT for a string with visible
    characters, and BLANK for None or a string that is empty or only whitespace."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return BLANK
    # bool is a subclass of int in Python, so it must be recognised before numbers are.
    if isinstance(value, bool):
        return BOOLEAN
    if isinstance(value, (int, float)):
        return NUMBER
    return TEXT


def sort_key(value) -> tuple:
    """Orders non-blank cells: every number before every text, every text before every boolean.

    Numbers compare by value (2 == 2.0), text compares without regard to case, and False comes
    before True.
    """
    kind = cell_kind(value)
    if kind == TEXT:
        return kind, value.casefold()
    return kind, value
