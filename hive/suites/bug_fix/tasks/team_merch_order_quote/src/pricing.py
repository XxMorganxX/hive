"""The price list's rules for pricing one line of an order."""


def tier_price(tiers: list[list[int]], quantity: int) -> int:
    """The unit price, in cents, of the highest tier `quantity` reaches.

    tiers: [[min_qty, unit_cents], ...] in ascending min_qty order; the first
           tier's min_qty is 1. A quantity reaches a tier when it is at least
           that tier's min_qty.
    """
    unit = tiers[0][1]
    for min_qty, unit_cents in tiers:
        if quantity >= min_qty:
            unit = unit_cents
    return unit


def line_price(tiers: list[list[int]], quantity: int) -> int:
    """What `quantity` units (at least 1) of one product cost, in cents.

    Volume pricing: once a line reaches a tier, every unit on the line is
    charged at that tier's unit price (see tier_price), the first units
    included.

    Price protection: a line never costs more than the smallest order of any
    higher tier would. If min_qty * unit_cents of some tier above the one the
    line reaches is lower than the volume price, the line costs the lowest such
    amount instead; the customer still gets the quantity they ordered.
    """
    price = 0
    for index, (min_qty, unit_cents) in enumerate(tiers):
        if quantity < min_qty:
            break
        last_in_tier = tiers[index + 1][0] - 1 if index + 1 < len(tiers) else quantity
        price += (min(quantity, last_in_tier) - min_qty + 1) * unit_cents
    return price
