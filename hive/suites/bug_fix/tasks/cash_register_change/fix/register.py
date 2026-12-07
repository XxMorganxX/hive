"""Change for cash sales at the till."""

# Bills and coins in the drawer, largest first, with their value in cents. Money is counted in
# whole cents because binary floats cannot represent most decimal amounts exactly.
DENOMINATIONS = (
    ("twenty", 2000),
    ("ten", 1000),
    ("five", 500),
    ("one", 100),
    ("quarter", 25),
    ("dime", 10),
    ("nickel", 5),
    ("penny", 1),
)
CENTS_PER_DOLLAR = 100
NICKEL = 5


def _to_cents(dollars: float) -> int:
    """Exact cents for a dollar amount with at most two decimal places."""
    return round(dollars * CENTS_PER_DOLLAR)


def make_change(price: float, paid: float, round_to_nickel: bool = False) -> dict:
    """The change to hand back when a customer pays `paid` dollars for a `price`-dollar sale.

    Amounts arrive from the point-of-sale terminal as dollars with at most two decimal places,
    such as 4.7 or 12.35, and mean exactly that many dollars and cents.

    The change is paid out with the fewest bills and coins: take as many of the largest
    denomination as fit, then the next, and so on down to pennies. When `round_to_nickel` is
    set (for stores that no longer stock pennies), the change is first rounded to the nearest
    5 cents: 1 or 2 extra cents round down, 3 or 4 round up.

    Returns {"change_cents": the change in cents as an int,
             "pieces": [[denomination name, count], ...] for each denomination used, largest
                       first}.
    Raises ValueError if `paid` is less than `price` or either is negative.
    """
    if price < 0 or paid < 0:
        raise ValueError("amounts must not be negative")
    change = _to_cents(paid) - _to_cents(price)
    if change < 0:
        raise ValueError(f"paid {paid} is less than the price {price}")
    if round_to_nickel:
        change = (change + NICKEL // 2) // NICKEL * NICKEL
    pieces = []
    remaining = change
    for name, value in DENOMINATIONS:
        count, remaining = divmod(remaining, value)
        if count:
            pieces.append([name, count])
    return {"change_cents": change, "pieces": pieces}
