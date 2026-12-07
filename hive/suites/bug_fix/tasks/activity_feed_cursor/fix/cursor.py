"""Feed order and the opaque cursors that mark a place in it."""

import base64
import json


def feed_order_key(entry: dict) -> tuple[str, str]:
    """Sort key for feed order: newest first, and for entries posted at the same moment,
    the larger id first. Sort with reverse=True."""
    return (entry["posted_at"], entry["id"])


def encode_cursor(entry: dict) -> str:
    """A cursor marking the place just after `entry` in feed order."""
    payload = json.dumps({"posted_at": entry["posted_at"], "id": entry["id"]})
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))


def comes_after(entry: dict, cursor: str) -> bool:
    """Whether `entry` comes later in feed order than the entry the cursor was made from."""
    place = _decode_cursor(cursor)
    # Compare the whole feed-order key: entries that share the cursor entry's timestamp
    # but have a smaller id still come after it.
    return feed_order_key(entry) < (place["posted_at"], place["id"])
