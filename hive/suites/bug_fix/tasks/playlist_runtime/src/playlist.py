"""Summary line for the playlist screen."""

from durations import format_duration, parse_duration


def playlist_summary(tracks: list[tuple[str, str]]) -> dict:
    """How many tracks a playlist has, how long it runs and which track is longest.

    `tracks` is a list of (title, length) pairs, with each length written as M:SS or H:MM:SS
    (see durations.parse_duration).

    Returns:
        {
            "tracks": number of tracks,
            "total": the combined length as H:MM:SS,
            "longest": title of the longest track, the first one listed if several tie,
                       or None for an empty playlist,
        }
    """
    total_seconds = 0
    longest_title = None
    longest_seconds = -1
    for title, length in tracks:
        seconds = parse_duration(length)
        total_seconds += seconds
        if seconds > longest_seconds:
            longest_title, longest_seconds = title, seconds
    return {"tracks": len(tracks), "total": format_duration(total_seconds), "longest": longest_title}
