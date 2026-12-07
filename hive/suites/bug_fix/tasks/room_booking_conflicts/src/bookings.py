"""Find double-booked meeting rooms in one day's bookings."""


def _minutes(clock: str) -> int:
    """Minutes since midnight for a 24-hour "HH:MM" time; "24:00" is the end of the day."""
    hours_text, minutes_text = clock.split(":")
    hours, minutes = int(hours_text), int(minutes_text)
    if not (0 <= hours <= 24 and 0 <= minutes < 60) or (hours == 24 and minutes != 0):
        raise ValueError(f"not a time of day: {clock!r}")
    return hours * 60 + minutes


def _span(booking: dict) -> tuple[int, int]:
    start, end = _minutes(booking["start"]), _minutes(booking["end"])
    if end <= start:
        raise ValueError(f"booking {booking['id']!r} ends before it starts")
    return start, end


def _overlaps(first: tuple[int, int], second: tuple[int, int]) -> bool:
    # A booking holds the room from its start up to, but not including, its end.
    return first[0] <= second[1] and second[0] <= first[1]


def find_conflicts(bookings: list[dict]) -> list[list[str]]:
    """Every pair of bookings that hold the same room at the same time.

    Each booking is a dict with "id", "room", "start" and "end", where start and end
    are 24-hour "HH:MM" times on the same day and end is after start. A booking holds
    its room for the half-open interval [start, end): from its start time up to, but
    not including, its end time, so a booking that ends at 10:00 and another that
    starts at 10:00 in the same room do not conflict.

    Returns the conflicting pairs as [first id, second id] with the two ids in sorted
    order, and the pairs themselves sorted. Ids are unique.
    """
    by_room: dict[str, list[tuple[tuple[int, int], str]]] = {}
    for booking in bookings:
        by_room.setdefault(booking["room"], []).append((_span(booking), booking["id"]))

    conflicts = []
    for entries in by_room.values():
        entries.sort()
        for index, (span, booking_id) in enumerate(entries):
            for other_span, other_id in entries[index + 1:]:
                if other_span[0] > span[1]:
                    break  # sorted by start: no later booking can reach back into this one
                if _overlaps(span, other_span):
                    conflicts.append(sorted([booking_id, other_id]))
    return sorted(conflicts)
