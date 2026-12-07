"""Replaying the coordinator's log against the volunteer shift board."""

from board import ShiftBoard


def run_week(capacities: dict[str, int], log: list[list]) -> dict:
    """Apply the week's log entries in order and collect what was printed.

    `capacities` is {shift: how many volunteers it takes}. Entries:
        ["sign", shift, name]          sign a volunteer up
        ["withdraw", shift, name]      take a volunteer off a shift
        ["door", shift]                print the door list: the shift's volunteers in
                                       alphabetical order
        ["briefing", shift, lead]      print the briefing: the lead first, then the rest
                                       of the crew in sign-up order; None if the lead
                                       isn't signed up for the shift
        ["status", shift]              print {"signed": number signed up, "left": places
                                       left}; None for an unknown shift
    Every printout shows the shift as it stood when it was printed.

    Returns {"printed": [each printout, in order],
             "refused": [indexes of the "sign" and "withdraw" entries the board refused]}.
    """
    board = ShiftBoard(capacities)
    printed: list = []
    refused: list[int] = []
    for index, (kind, shift, *rest) in enumerate(log):
        if kind == "sign":
            if not board.sign_up(shift, rest[0]):
                refused.append(index)
        elif kind == "withdraw":
            if not board.withdraw(shift, rest[0]):
                refused.append(index)
        elif kind == "door":
            names = board.volunteers(shift)
            names.sort()
            printed.append(names)
        elif kind == "briefing":
            printed.append(briefing(board.volunteers(shift), rest[0]))
        elif kind == "status":
            left = board.places_left(shift)
            printed.append(None if left is None else {"signed": len(board.volunteers(shift)), "left": left})
        else:
            raise ValueError(f"unknown log entry {kind!r}")
    return {"printed": printed, "refused": refused}


def briefing(crew: list[str], lead: str) -> list[str] | None:
    """`crew` reordered with the lead first, or None if the lead isn't in it."""
    if lead not in crew:
        return None
    crew.remove(lead)
    crew.insert(0, lead)
    return crew
