"""Change for cash sales at the till."""

# Bills and coins in the drawer, largest first, with their value in dollars.
DENOMINATIONS = (
    ("twenty", 20.00),
    ("ten", 10.00),
    ("five", 5.00),
    ("one", 1.00),
    ("quarter", 0.25),
    ("dime", 0.10),
    ("nickel", 0.05),
    ("penny", 0.01),
)
NICKEL_STEPS_PER_DOLLAR = 20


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
    if paid < price:
        raise ValueError(f"paid {paid} is less than the price {price}")
    change = paid - price
    if round_to_nickel:
        change = round(change * NICKEL_STEPS_PER_DOLLAR) / NICKEL_STEPS_PER_DOLLAR
    pieces = []
    remaining = change
    for name, value in DENOMINATIONS:
        count = int(remaining // value)
        if count:
            pieces.append([name, count])
            remaining -= count * value
    return {"change_cents": int(change * 100), "pieces": pieces}
