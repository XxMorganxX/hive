"""Money amounts: reading them from text, rounding them to cents and writing them out.

Amounts are Decimals throughout, never floats, so that cents add up exactly.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def parse_money(text: str) -> Decimal:
    """An amount written as plain decimal text, such as "12.5", "-3.00" or "0.125".

    Surrounding whitespace is ignored. Digits beyond the cent are kept until the amount is rounded.
    """
    return Decimal(text.strip())


def round_to_cents(amount: Decimal) -> Decimal:
    """`amount` rounded to the nearest whole cent, the shop's way.

    An amount exactly half way between two cents is rounded away from zero: 0.125 becomes 0.13
    and -0.125 becomes -0.13. Every other amount goes to the nearer cent.
    """
    # Decimal's default rounding is half-to-even, which would send 0.125 to 0.12;
    # the shop rounds halves away from zero.
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def format_money(amount: Decimal) -> str:
    """A whole-cent amount written with exactly two decimals: "4.50", "-12.00". Zero is "0.00"."""
    if amount == 0:
        amount = abs(amount)  # never write "-0.00"
    return f"{amount:.2f}"
