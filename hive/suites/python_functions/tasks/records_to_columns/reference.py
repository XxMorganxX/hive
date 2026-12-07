def records_to_columns(records: list[dict], fill=None) -> dict[str, list]:
    keys: dict[str, None] = {}
    for record in records:
        keys.update(dict.fromkeys(record))
    return {key: [record[key] if key in record else fill for record in records] for key in keys}
