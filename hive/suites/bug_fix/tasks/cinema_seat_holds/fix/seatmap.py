"""Seats for one screening, with the short holds customers get while they pay."""

HOLD_MINUTES = 10
MAX_HOLDS_PER_CUSTOMER = 2


class SeatMap:
    """The seats of one screening and who holds or has bought each.

    A hold placed or extended at minute t is live while now < t + HOLD_MINUTES;
    from minute t + HOLD_MINUTES on it has lapsed. A lapsed hold counts for
    nothing anywhere: its seat is free again, it doesn't count towards the
    customer's MAX_HOLDS_PER_CUSTOMER, and it can't be extended, bought or
    released. Every method takes the current minute, `now`; calls come in
    time order.
    """

    def __init__(self, seats: list[str]):
        self.seats = list(seats)
        self.holds: dict[str, tuple[str, int]] = {}  # seat -> (customer, minute the hold lapses)
        self.sold: dict[str, str] = {}  # seat -> customer

    def _held_at(self, seat: str, now: int) -> bool:
        hold = self.holds.get(seat)
        return hold is not None and now < hold[1]

    def _drop_lapsed(self, now: int) -> None:
        # A lapsed hold counts for nothing anywhere, so forget it before anything
        # looks at self.holds.
        for seat in [seat for seat in self.holds if not self._held_at(seat, now)]:
            del self.holds[seat]

    def free_seats(self, now: int) -> list[str]:
        """The seats nobody has bought or holds (live), in seat-map order."""
        return [seat for seat in self.seats if seat not in self.sold and not self._held_at(seat, now)]

    def live_holds(self, now: int) -> dict[str, str]:
        """{seat: customer} for every live hold."""
        return {seat: customer for seat, (customer, _) in self.holds.items() if self._held_at(seat, now)}

    def hold(self, seat: str, customer: str, now: int) -> str:
        """Hold a seat for `customer` for HOLD_MINUTES.

        Returns "unknown" for a seat not in the map, "taken" when the seat is sold
        or under a live hold (the customer's own included), "limit" when the
        customer already has MAX_HOLDS_PER_CUSTOMER live holds, and "held" otherwise.
        """
        self._drop_lapsed(now)
        if seat not in self.seats:
            return "unknown"
        if seat in self.sold or seat in self.holds:
            return "taken"
        if sum(1 for holder, _ in self.holds.values() if holder == customer) >= MAX_HOLDS_PER_CUSTOMER:
            return "limit"
        self.holds[seat] = (customer, now + HOLD_MINUTES)
        return "held"

    def extend(self, seat: str, customer: str, now: int) -> str:
        """Restart the customer's live hold on the seat from now: "extended", or "not_held"."""
        self._drop_lapsed(now)
        hold = self.holds.get(seat)
        if hold is None or hold[0] != customer:
            return "not_held"
        self.holds[seat] = (customer, now + HOLD_MINUTES)
        return "extended"

    def buy(self, seat: str, customer: str, now: int) -> str:
        """Buy a seat the customer holds (live): "sold", or "not_held"."""
        self._drop_lapsed(now)
        hold = self.holds.get(seat)
        if hold is None or hold[0] != customer:
            return "not_held"
        del self.holds[seat]
        self.sold[seat] = customer
        return "sold"

    def release(self, seat: str, customer: str, now: int) -> str:
        """Give up the customer's live hold on the seat: "released", or "not_held"."""
        self._drop_lapsed(now)
        hold = self.holds.get(seat)
        if hold is None or hold[0] != customer:
            return "not_held"
        del self.holds[seat]
        return "released"
