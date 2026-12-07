"""Reading the order export into a header and rows of fields."""

import csv
import io


def parse_export(text: str) -> tuple[list[str], list[list[str]]]:
    """Split an export into its header (column names) and its data rows.

    Blank lines are dropped. An empty export has an empty header and no rows.
    """
    # The export is RFC 4180 CSV: a quoted field may hold commas, doubled quotes and line
    # breaks, so records must be read with a CSV parser, not split by line and comma.
    records = [record for record in csv.reader(io.StringIO(text, newline="")) if any(field.strip() for field in record)]
    if not records:
        return [], []
    header = [name.strip() for name in records[0]]
    return header, records[1:]
