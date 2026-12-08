"""Sharing an order-level coupon across the order's lines.

All amounts are whole cents. Each line's share of the coupon is proportional
to the line's amount: line amount * coupon / order subtotal. Shares must add
up to exactly the coupon, so they are worked out by largest remainder:

1. Every line first gets its exact share rounded down to a whole cent.
2. The cents still unallocated go one each to the lines whose exact shares
   had the largest fractional parts.
3. When fractional parts are equal, the line with the larger amount gets the
   cent first; among equal amounts, the line that comes earlier in the order.

No line gets more than one of these extra cents.
"""


def coupon_shares(amounts, coupon):
    """Return each line's share of ``coupon``, in the order of ``amounts``.

    ``amounts`` are positive line amounts in cents and ``coupon`` is the
    coupon in cents, at most their sum.
    """
    subtotal = sum(amounts)
    shares = []
    remainders = []
    for amount in amounts:
        quotient, remainder = divmod(amount * coupon, subtotal)
        shares.append(quotient)
        remainders.append(remainder)
    leftover = coupon - sum(shares)
    order = sorted(
        range(len(amounts)),
        key=lambda index: (-remainders[index], -amounts[index], index),
    )
    for index in order[:leftover]:
        shares[index] += 1
    return shares
