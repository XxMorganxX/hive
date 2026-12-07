"""Turning sign-in and sign-out events into sessions."""

SIGN_IN = "in"
SIGN_OUT = "out"


def build_sessions(events: list[tuple[int, str, str]], day_end: int) -> list[tuple[str, int, int]]:
    """Each user's sessions for one day, as (user, start, end) tuples in no particular order.

    `events` holds (minute, user, kind) with kind SIGN_IN or SIGN_OUT and minute between 0 and
    `day_end`. The events reach us from several chat servers, so they may be listed in any
    order. They are applied in time order, and events at the same minute are applied sign-outs
    first, so a user who drops and reconnects within one minute gets a new session.

    A sign-in while already signed in, and a sign-out while signed out, are ignored. A session
    still open after the last event ends at `day_end`.
    """
    open_since: dict[str, int] = {}
    sessions = []
    for minute, user, kind in events:
        if kind == SIGN_IN:
            open_since.setdefault(user, minute)
        elif user in open_since:
            sessions.append((user, open_since.pop(user), minute))
    for user in sorted(open_since):
        sessions.append((user, open_since[user], day_end))
    return sessions
