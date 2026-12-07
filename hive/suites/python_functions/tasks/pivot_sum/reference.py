def _is_used(record: dict, row_key: str, column_key: str, value_key: str) -> bool:
    if not all(key in record for key in (row_key, column_key, value_key)):
        return False
    value = record[value_key]
    return (
        isinstance(record[row_key], str)
        and isinstance(record[column_key], str)
        and isinstance(value, int)
        and not isinstance(value, bool)
    )


def pivot_sum(records: list[dict], row_key: str, column_key: str, value_key: str) -> dict[str, dict[str, int]]:
    used = [record for record in records if _is_used(record, row_key, column_key, value_key)]
    columns = {record[column_key] for record in used}
    table: dict[str, dict[str, int]] = {}
    for record in used:
        row = table.setdefault(record[row_key], dict.fromkeys(columns, 0))
        row[record[column_key]] += record[value_key]
    return table
