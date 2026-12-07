"""Card processing fees, and the charge that covers them."""

from fractions import Fraction

# card type -> (percentage fee in basis points, fixed fee in cents, minimum fee in cents)
CARD_FEES = {
    "debit": (90, 15, 0),
    "credit": (190, 25, 0),
    "international": (325, 30, 0),
    "corporate": (275, 0, 60),
}
BASIS_POINTS = 10_000


def round_half_up(value: Fraction) -> int:
    """`value` (not negative) rounded to a whole number, an exact half rounded up."""
    return int((value * 2 + 1) // 2)


def processing_fee(charge: int, card: str) -> int:
    """The processor's fee, in cents, for charging `charge` cents to a card of this type.

    The fee is the percentage of the charge, rounded to the nearest cent with an exact half
    cent rounded up, plus the fixed fee; if that comes to less than the card's minimum fee,
    the fee is the minimum instead.
    """
    rate, fixed, minimum = CARD_FEES[card]
    fee = round_half_up(Fraction(charge * rate, BASIS_POINTS)) + fixed
    return max(fee, minimum)


def gross_up(amount: int, card: str) -> int:
    """The charge, in cents, that passes the card fee on to the customer.

    It is the smallest whole number of cents whose charge, less processing_fee on that charge,
    leaves us at least `amount` cents. We never receive less than `amount`, and we never
    charge a cent more than that requires.
    """
    low = amount  # the fee is never negative, so no smaller charge can be enough
    high = amount
    while high - processing_fee(high, card) < amount:
        high *= 2
    while low < high:  # what we keep never goes down as the charge goes up
        middle = (low + high) // 2
        if middle - processing_fee(middle, card) >= amount:
            high = middle
        else:
            low = middle + 1
    return low
