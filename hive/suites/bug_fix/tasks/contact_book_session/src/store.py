"""The contact store: the saved copy of every contact record."""

import copy


class Store:
    """Saved contact records by id. Reads and writes copy, so the saved rows can only
    change through `write`."""

    def __init__(self, rows: list[dict]):
        self._rows = {row["id"]: copy.deepcopy(row) for row in rows}

    def read(self, record_id: str) -> dict:
        return copy.deepcopy(self._rows[record_id])

    def write(self, record: dict) -> None:
        self._rows[record["id"]] = copy.deepcopy(record)
