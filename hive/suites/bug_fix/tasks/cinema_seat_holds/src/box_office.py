"""Replaying a screening's box-office activity."""

from seatmap import SeatMap


def run_screening(seats: list[str], events: list[list]) -> dict:
    """Replay the events against a fresh seat map and report what happened.

    seats:  the screening's seats, in seat-map order.
    events: [minute, action, ...] in time order, where action is one of
              "hold", "extend", "buy", "release"  followed by seat and customer
              "free"                              (nothing more): list the free seats
            and each is passed to the SeatMap method of the same name (free_seats
            for "free") with the event's minute as `now`.

    Returns {"results": each event's return value, in order,
             "sold": {seat: customer},
             "held": {seat: customer} for the holds still live at the last event's
                     minute (minute 0 when there are no events)}.
    """
    seat_map = SeatMap(seats)
    results = []
    for minute, action, *rest in events:
        if action == "free":
            results.append(seat_map.free_seats(minute))
        elif action in ("hold", "extend", "buy", "release"):
            seat, customer = rest
            results.append(getattr(seat_map, action)(seat, customer, minute))
        else:
            raise ValueError(f"unknown action {action!r}")
    last_minute = events[-1][0] if events else 0
    return {"results": results, "sold": dict(seat_map.sold), "held": seat_map.live_holds(last_minute)}
