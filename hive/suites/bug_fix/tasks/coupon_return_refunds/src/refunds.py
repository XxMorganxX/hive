"""Refunds for returned lines of an order paid with a coupon."""

from decimal import Decimal

from allocation import coupon_shares


def to_cents(text):
    """Cents in a money string such as ``"12.50"``."""
    return int(Decimal(text) * 100)


def from_cents(cents):
    """Money string with two decimals for a whole number of cents."""
    return str((Decimal(cents) / 100).quantize(Decimal("0.01")))


def return_refund(lines, coupon, returned):
    """Return ``{"paid": [...], "refund": str}`` for an order and a return.

    ``lines`` are the order's line amounts as money strings, ``coupon`` the
    coupon applied to the whole order and ``returned`` the indexes of the
    lines being sent back, each at most once. ``paid`` gives what the
    customer paid for each line after its share of the coupon (see
    ``allocation``); ``refund`` is the sum of ``paid`` over the returned
    lines.
    """
    amounts = [to_cents(text) for text in lines]
    shares = coupon_shares(amounts, to_cents(coupon))
    paid = [amount - share for amount, share in zip(amounts, shares)]
    refund = sum(paid[index] for index in returned)
    return {"paid": [from_cents(cents) for cents in paid], "refund": from_cents(refund)}
