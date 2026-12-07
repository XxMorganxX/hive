"""Online-time report for the support team's dashboard."""

from sessions import build_sessions


def presence_report(events: list[tuple[int, str, str]], day_end: int) -> dict:
    """How long each support agent was online during one day.

    `events` are the day's sign-in and sign-out events and `day_end` the minute the day ends;
    sessions are built from them as sessions.build_sessions describes.

    Returns:
        {
            "minutes": {user: total minutes online, ...} in user-name order,
            "sessions": {user: number of sessions, ...} in user-name order,
            "longest": [user, start, end] of the longest session, or None when there are no
                       sessions; among equally long sessions, the one that started first, and
                       then the user whose name comes first,
        }
    A session from minute s to minute e lasts e - s minutes. Users with no session are left out.
    """
    sessions = build_sessions(events, day_end)
    minutes: dict[str, int] = {}
    counts: dict[str, int] = {}
    for user, start, end in sessions:
        minutes[user] = minutes.get(user, 0) + end - start
        counts[user] = counts.get(user, 0) + 1
    longest = min(sessions, key=lambda session: (session[1] - session[2], session[1], session[0]), default=None)
    return {
        "minutes": {user: minutes[user] for user in sorted(minutes)},
        "sessions": {user: counts[user] for user in sorted(counts)},
        "longest": None if longest is None else list(longest),
    }
