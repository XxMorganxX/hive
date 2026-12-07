"""Reading the tab-separated export of the club's sign-up sheet."""


def read_rows(text: str) -> list[list[str]]:
    """Split tab-separated text into rows of fields.

    Rows end at a line break ("\\n" or "\\r\\n"). Fields are separated by a single tab
    character, so an empty field (two tabs in a row, or a tab at the start or end of the
    line) is an empty string and every row of a well-formed export has as many fields as
    its header. Spaces inside a field are part of it; spaces around a field are trimmed.
    Lines that are empty or hold only whitespace are dropped.
    """
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        rows.append([field.strip() for field in line.split("\t")])
    return rows
