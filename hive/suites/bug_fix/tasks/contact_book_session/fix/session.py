"""A unit of work over the contact store: edit loaded records, then commit or roll back."""

import copy

from store import Store


class Session:
    """Tracks the records loaded through it until they are committed or rolled back.

    Each record has a clean state: its contents when it was loaded, or when it was
    last committed or rolled back. The clean state is a copy, so editing a record,
    at any depth (replacing a field, appending to a list, changing a nested mapping),
    never changes the clean state.

    - load(id) returns the session's record for that id; loading the same id again
      returns the same object.
    - dirty() is the sorted ids of loaded records that differ from their clean state.
    - commit() writes every dirty record to the store and returns their sorted ids;
      the committed contents become the new clean state.
    - rollback() puts every loaded record back to its clean state, in place, so code
      holding a record sees the rollback.
    """

    def __init__(self, store: Store):
        self._store = store
        self._records: dict[str, dict] = {}
        self._clean: dict[str, dict] = {}

    def load(self, record_id: str) -> dict:
        if record_id not in self._records:
            record = self._store.read(record_id)
            self._records[record_id] = record
            self._clean[record_id] = copy.deepcopy(record)
        return self._records[record_id]

    def dirty(self) -> list[str]:
        return sorted(record_id for record_id, record in self._records.items() if record != self._clean[record_id])

    def commit(self) -> list[str]:
        written = self.dirty()
        for record_id in written:
            record = self._records[record_id]
            self._store.write(record)
            self._clean[record_id] = copy.deepcopy(record)
        return written

    def rollback(self) -> None:
        for record_id, record in self._records.items():
            record.clear()
            record.update(copy.deepcopy(self._clean[record_id]))
