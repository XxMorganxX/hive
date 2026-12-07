"""Turning application events into lines for the append-only event log."""

from jsonwriter import encode

FIELD_ORDER = ("seq", "kind", "actor", "payload")


def encode_event(seq: int, kind: str, actor: str | None, payload: dict) -> str:
    """Return one event as a single line of JSON, without a trailing newline.

    The line is a JSON object with the keys "seq", "kind", "actor" and "payload", in that
    order, written by jsonwriter.encode (so it is ASCII-only, compact JSON). actor is
    null for system events. payload is any dict jsonwriter.encode accepts and is written
    as given, keeping its key order.
    """
    event = {"seq": seq, "kind": kind, "actor": actor, "payload": payload}
    return encode({field: event[field] for field in FIELD_ORDER})
