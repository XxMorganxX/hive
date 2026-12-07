"""Scripted edits to the contact book, used to check the session end to end."""

import copy

from session import Session
from store import Store


def run_script(rows: list[dict], script: list[list]) -> list:
    """Run a script of steps against a store holding `rows`; return what the report steps showed.

    Edit steps load the record through the session and change it in place:
        ["set", id, field, value]           record[field] = value
        ["append", id, field, value]        record[field].append(value)
        ["put", id, field, key, value]      record[field][key] = value
    Session steps:
        ["commit"]      commit; reports the ids written
        ["rollback"]    roll back
    Report steps:
        ["dirty"]       reports session.dirty()
        ["saved", id]   reports the record as the store holds it
        ["show", id]    reports the session's record for that id as it is now
    """
    store = Store(rows)
    session = Session(store)
    reports: list = []
    for kind, *details in script:
        if kind == "set":
            record_id, field, value = details
            session.load(record_id)[field] = value
        elif kind == "append":
            record_id, field, value = details
            session.load(record_id)[field].append(value)
        elif kind == "put":
            record_id, field, key, value = details
            session.load(record_id)[field][key] = value
        elif kind == "commit":
            reports.append(session.commit())
        elif kind == "rollback":
            session.rollback()
        elif kind == "dirty":
            reports.append(session.dirty())
        elif kind == "saved":
            reports.append(store.read(details[0]))
        elif kind == "show":
            # A copy, so later steps can't change what this step reported.
            reports.append(copy.deepcopy(session.load(details[0])))
        else:
            raise ValueError(f"unknown step {kind!r}")
    return reports
