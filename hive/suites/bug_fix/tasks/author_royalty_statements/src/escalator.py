"""The standard royalty escalator.

Copies of a book are numbered by lifetime sales: the first copy ever sold is
copy 1. A copy earns the rate of the tier its number falls in, as a share of
the list price.
"""

from decimal import Decimal

# (last copy number in the tier, rate); None means "and every copy after".
TIERS = [
    (5000, Decimal("0.10")),
    (10000, Decimal("0.125")),
    (None, Decimal("0.15")),
]


def royalty_for_copies(first, last, list_price):
    """Exact royalty for copies numbered ``first`` to ``last`` inclusive.

    ``first`` and ``last`` are lifetime copy numbers with ``1 <= first``;
    when ``last < first`` there are no copies and the royalty is zero.
    ``list_price`` is a Decimal. The result is not rounded.
    """
    total = Decimal(0)
    tier_start = 1
    for tier_end, rate in TIERS:
        low = max(first, tier_start)
        high = last if tier_end is None else min(last, tier_end)
        if high >= low:
            total += (high - low + 1) * rate * list_price
        if tier_end is None:
            break
        tier_start = tier_end + 1
    return total
