"""Cursor pagination over the activity feed."""

from cursor import comes_after, encode_cursor, feed_order_key

# A guard against a cursor that never advances: no real feed needs this many pages.
MAX_PAGES = 1_000


def fetch_page(entries: list[dict], cursor: str | None, limit: int) -> dict:
    """One page of the feed.

    entries: dicts with "id" and "posted_at" (an ISO 8601 timestamp such as
             "2026-03-01T09:15:00", all in the same format, so they order as
             strings). Ids are unique.
    cursor:  None for the first page, otherwise the "next_cursor" of the previous page.
    limit:   the most entries on a page, at least 1.

    Feed order is newest first; entries posted at the same moment are ordered by id,
    larger first (ids compare as strings). A page holds the next `limit` entries in
    feed order after the cursor. Returns {"ids": the page's entry ids in feed order,
    "next_cursor": a cursor for the following page, or None when no entries follow
    this page}.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1")
    remaining = sorted(entries, key=feed_order_key, reverse=True)
    if cursor is not None:
        remaining = [entry for entry in remaining if comes_after(entry, cursor)]
    page = remaining[:limit]
    more = len(remaining) > limit
    return {
        "ids": [entry["id"] for entry in page],
        "next_cursor": encode_cursor(page[-1]) if more else None,
    }


def walk_pages(entries: list[dict], limit: int) -> list[list[str]]:
    """Scroll through the whole feed: the ids on each page, first page first.

    Follows next_cursor from the first page until it is None. An empty feed has no
    pages, so the result is [].
    """
    pages = []
    cursor = None
    for _ in range(MAX_PAGES):
        page = fetch_page(entries, cursor, limit)
        if page["ids"]:
            pages.append(page["ids"])
        cursor = page["next_cursor"]
        if cursor is None:
            return pages
    raise RuntimeError("the feed did not run out of pages")
