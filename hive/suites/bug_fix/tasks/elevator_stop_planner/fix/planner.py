"""Plans the order in which a lift car answers the calls waiting for it."""

from calls import DOWN, UP, PendingCalls, opposite

# A plan never needs more steps than this; hitting it means the calls can't be answered.
MAX_STEPS = 1_000


def stop_order(floor: int, direction: str, car_calls: list[int], hall_calls: list[list]) -> list[int]:
    """The floors the car stops at, in order, until every waiting call has been answered.

    The car is standing at `floor` with its doors closed, set to travel in `direction` (UP or
    DOWN). `car_calls` are the floors passengers inside the car have pressed; `hall_calls` are
    [floor, UP or DOWN] buttons pressed on the landings. No call is waiting at the car's own
    floor. A floor counts as "ahead" when it lies beyond the car in its direction of travel.

    The car follows directional collective control:

    1. Its next stop is the nearest floor ahead with a car call or a hall call for its own
       direction. A hall call for the other direction does not stop it on the way.
    2. If no such floor is ahead but calls are still waiting ahead (they can only be hall calls
       for the other direction), its next stop is the farthest of those floors.
    3. If no call at all is waiting ahead, the car turns round where it is, without stopping,
       and carries on by rule 1 in the other direction.
    4. At a stop it answers the car call there and the hall call there for its direction of
       travel. Then, if no call is waiting ahead of it any more, it turns round at that stop
       and also answers the hall call there for its new direction. A hall call for the other
       direction at a floor where the car stops but does not turn round keeps waiting, and is
       answered on a later stop at that floor.

    For example, a car at floor 2 going up, with a car call for 9 and someone at floor 6 who
    wants to go down, stops at 9 and then at 6: [9, 6].
    """
    if direction not in (UP, DOWN):
        raise ValueError(f"direction must be {UP!r} or {DOWN!r}")
    calls = PendingCalls(car_calls, hall_calls)
    if calls.waiting_at(floor):
        raise ValueError("no call may be waiting at the car's own floor")
    stops = []
    for _ in range(MAX_STEPS):
        if not calls:
            return stops
        ahead = calls.floors_ahead(floor, direction)
        if not ahead:
            direction = opposite(direction)
            continue
        on_the_way = [candidate for candidate in ahead if calls.stops_for(candidate, direction)]
        if on_the_way:
            floor = min(on_the_way, key=lambda candidate: abs(candidate - floor))
        else:
            # Only calls for the other direction are ahead: go to the farthest one.
            floor = max(ahead, key=lambda candidate: abs(candidate - floor))
        stops.append(floor)
        calls.answer(floor, direction)
        if not calls.floors_ahead(floor, direction):
            direction = opposite(direction)
            calls.answer(floor, direction)
    raise RuntimeError("the calls could not all be answered")
