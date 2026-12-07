"""The food bank's volunteer shift board: who signed up for which shift."""


class ShiftBoard:
    """Sign-ups for each shift, kept in the order people signed up.

    Sign-up order matters: the coordinator phones people in that order when a shift
    changes, and the shift briefing lists the crew in it.
    """

    def __init__(self, capacities: dict[str, int]):
        self._capacity = dict(capacities)
        self._signups: dict[str, list[str]] = {shift: [] for shift in capacities}

    def sign_up(self, shift: str, name: str) -> bool:
        """Add `name` at the end of the shift's list. Refused for an unknown shift, a full
        shift, or someone already signed up for that shift."""
        names = self._signups.get(shift)
        if names is None or name in names or len(names) >= self._capacity[shift]:
            return False
        names.append(name)
        return True

    def withdraw(self, shift: str, name: str) -> bool:
        """Take `name` off the shift. Refused if they aren't signed up for it."""
        names = self._signups.get(shift)
        if names is None or name not in names:
            return False
        names.remove(name)
        return True

    def places_left(self, shift: str) -> int | None:
        """How many more people the shift can take, or None for an unknown shift."""
        if shift not in self._signups:
            return None
        return self._capacity[shift] - len(self._signups[shift])

    def volunteers(self, shift: str) -> list[str]:
        """The names signed up for `shift`, in sign-up order, as a list of the caller's
        own: changing the returned list never changes the board, and later changes to
        the board never change a list already returned. An unknown shift has none."""
        return list(self._signups.get(shift, []))
