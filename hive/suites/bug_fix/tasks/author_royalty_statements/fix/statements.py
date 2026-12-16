"""Half-yearly royalty statements for one book.

Each period reports net copies: copies sold minus copies returned, which is
negative when returns exceed sales. Lifetime sales after a period are the sum
of net copies up to and including it (never below zero in the data we get).

Earnings for a period:

* Sold copies are numbered on from the lifetime sales before the period. With
  3,000 copies already sold, a period of 2,500 net copies covers copies 3,001
  to 5,500, each at its own tier's rate (see ``escalator``).
* Returned copies are credited back at the rate they were paid at, newest
  first: a period of -400 copies after 5,200 lifetime sales takes back copies
  4,801 to 5,200, so the period earns minus their royalty.
* The period's exact amount is rounded once, half up, to whole cents.

Against the advance: earnings first repay the advance. What has been earned
beyond it, less everything already paid on earlier statements, is payable now;
if that is negative (returns after a payment), nothing is payable and the
shortfall is held back from later statements.
"""

from decimal import ROUND_HALF_UP, Decimal

from escalator import royalty_for_copies

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def period_earnings(sold_before, net_copies, list_price):
    """Royalty for one period's net copies after ``sold_before`` lifetime copies."""
    if net_copies >= 0:
        exact = royalty_for_copies(sold_before + 1, sold_before + net_copies, list_price)
    else:
        exact = -royalty_for_copies(sold_before + net_copies + 1, sold_before, list_price)
    return exact.quantize(CENT, rounding=ROUND_HALF_UP)


def royalty_statements(periods, advance):
    """Return one ``{"earned", "payable"}`` dict per period, amounts as strings.

    ``periods`` lists ``{"copies": int, "list_price": str}`` in date order and
    ``advance`` is the advance already paid, as a string such as ``"2000.00"``.
    """
    advance = Decimal(advance)
    lifetime = 0
    earned_total = ZERO
    paid_total = ZERO
    statements = []
    for period in periods:
        copies = period["copies"]
        earned = period_earnings(lifetime, copies, Decimal(period["list_price"]))
        lifetime += copies
        earned_total += earned
        payable = max(ZERO, max(ZERO, earned_total - advance) - paid_total)
        paid_total += payable
        statements.append({"earned": str(earned), "payable": str(payable)})
    return statements
