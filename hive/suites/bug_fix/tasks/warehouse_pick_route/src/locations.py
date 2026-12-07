"""Shelf locations on the warehouse floor."""

import re

_LOCATION = re.compile(r"A(\d{1,2})-B(\d{1,2})-L(\d)")


def parse_location(text: str) -> tuple[int, int, int]:
    """(aisle, bay, level) for a location written "A<aisle>-B<bay>-L<level>", such as "A07-B12-L2".

    Aisles are numbered from the front of the floor to the back, bays from the main walkway
    (bay 1) to the far wall, and levels from the floor (level 1) upwards. Surrounding spaces and
    lower-case letters are accepted.
    """
    match = _LOCATION.fullmatch(text.strip().upper())
    if match is None:
        raise ValueError(f"not a shelf location: {text!r}")
    aisle, bay, level = (int(group) for group in match.groups())
    if aisle == 0 or bay == 0 or level == 0:
        raise ValueError(f"aisles, bays and levels are numbered from 1: {text!r}")
    return aisle, bay, level


def format_location(aisle: int, bay: int, level: int) -> str:
    """The canonical way to write a location: "A07-B12-L2"."""
    return f"A{aisle:02d}-B{bay:02d}-L{level}"
