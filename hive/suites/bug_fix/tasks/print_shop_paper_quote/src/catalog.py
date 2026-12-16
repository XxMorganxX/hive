"""The print shop's paper catalogue and price list.

Every paper stock belongs to a family. Stocks in one family come off the
same press run, so the price per sheet is set per family, in volume tiers:
a tier (minimum_sheets, cents_per_sheet) applies once the order holds at
least minimum_sheets sheets of that family, counting every line of every
stock in the family together. The highest tier reached applies to every
sheet of the family in the order.
"""

STOCK_FAMILY = {
    "gloss": "coated",
    "silk": "coated",
    "matte": "coated",
    "bond": "uncoated",
    "recycled": "uncoated",
    "card": "board",
    "kraft": "board",
}

FAMILY_TIERS = {
    "coated": [(1, 12), (250, 9), (1000, 7)],
    "uncoated": [(1, 8), (500, 6), (2000, 4)],
    "board": [(1, 30), (100, 24), (400, 19)],
}

SETUP_CENTS_PER_STOCK = 400


def rate_for(family, sheets):
    """Cents per sheet for `sheets` sheets of `family` (sheets >= 1)."""
    rate = None
    for minimum, cents in FAMILY_TIERS[family]:
        if sheets >= minimum:
            rate = cents
    return rate
