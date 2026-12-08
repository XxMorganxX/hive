"""Pick lists for the warehouse floor, in the order a picker walks them."""

from locations import format_location, parse_location


def combine_lines(lines: list[list]) -> list[dict]:
    """Merge order lines that ask for the same SKU from the same location.

    `lines` holds [sku, location, quantity] for each line. Lines with the same SKU and the
    same location (after parse_location, so "a7-b3-l1" and "A07-B03-L1" are one location) become
    one line whose quantity is the sum, kept at the position of the first of them. Lines with a
    quantity of zero or less are dropped.
    """
    combined: dict[tuple, dict] = {}
    for sku, location, quantity in lines:
        if quantity <= 0:
            continue
        aisle, bay, level = parse_location(location)
        key = (sku, aisle, bay, level)
        if key in combined:
            combined[key]["quantity"] += quantity
        else:
            combined[key] = {"sku": sku, "aisle": aisle, "bay": bay, "level": level, "quantity": quantity}
    return list(combined.values())


def pick_order(lines: list[list]) -> list[list]:
    """The pick list for one walk through the warehouse, in walking order.

    `lines` holds [sku, location, quantity] for each order line, in the order the lines were
    entered; they are first combined by combine_lines.

    The picker follows a serpentine route, so that each aisle is left at the end where the
    next one is entered:

    - Aisles are visited in increasing aisle number. Only aisles with something to pick are
      visited; an aisle with nothing to pick is walked past and does not count as visited.
    - The first aisle visited is walked up (bays in increasing order), the second aisle visited
      is walked down (bays in decreasing order), the third up, and so on: the direction
      alternates with every aisle visited.
    - Within one bay, shelves are picked from the lowest level up, whichever way the aisle is
      being walked, because the picker faces the bay to pick from it.
    - Lines at the same location keep the order in which they were entered.

    Returns [sku, location, quantity] for each combined line in walking order, with the location
    written by format_location.
    """
    picks = combine_lines(lines)
    visited = sorted({pick["aisle"] for pick in picks})
    walks_down = {aisle for position, aisle in enumerate(visited) if position % 2 == 1}

    def walking_key(pick: dict) -> tuple:
        bay = -pick["bay"] if pick["aisle"] in walks_down else pick["bay"]
        return (pick["aisle"], bay, pick["level"])

    # sorted() is stable, so lines at one location stay in entry order.
    walk = sorted(picks, key=walking_key)
    return [
        [pick["sku"], format_location(pick["aisle"], pick["bay"], pick["level"]), pick["quantity"]]
        for pick in walk
    ]
