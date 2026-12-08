"""Converting amounts between currencies."""

from decimal import ROUND_HALF_UP, Decimal


def convert(amount: int, from_code: str, to_code: str, rate: str) -> int:
    """`amount` of currency `from_code` expressed in currency `to_code`.

    Both `amount` and the result are whole numbers of each currency's smallest unit.
    `rate` is the finance team's rate as decimal text: how many units of `to_code` one unit
    of `from_code` buys (for EUR from JPY, "0.0062" means 1 yen = 0.0062 euros). The result
    is rounded to the nearest smallest unit of `to_code`, halves rounding up. Converting a
    currency to itself returns the amount unchanged, whatever the rate.
    """
    if from_code == to_code:
        return amount
    converted = Decimal(amount) * Decimal(rate)
    return int(converted.quantize(Decimal(1), rounding=ROUND_HALF_UP))
