"""Till receipts with multi-buy offers (rules in ``offers``)."""

from decimal import Decimal

from offers import offer_for


def receipt_totals(lines, offers):
    """Return ``{"subtotal", "discount", "total"}`` as strings with two decimals.

    ``lines`` lists ``{"sku": str, "price": str, "qty": int}`` in the order
    the items were scanned; a SKU appears on at most one line. ``offers`` maps
    an offer name to its SKUs. The subtotal is every unit at full price, the
    discount is the price of every free unit, and the total is the subtotal
    less the discount.
    """
    subtotal = Decimal("0.00")
    units_by_offer = {}
    for line in lines:
        price = Decimal(line["price"])
        subtotal += price * line["qty"]
        offer = offer_for(line["sku"], offers)
        if offer is not None:
            units_by_offer.setdefault(offer, []).extend([price] * line["qty"])
    discount = Decimal("0.00")
    for units in units_by_offer.values():
        # sorted() is stable, so equal prices keep the basket's line order.
        units = sorted(units, reverse=True)
        for end in range(3, len(units) + 1, 3):
            discount += units[end - 1]
    return {
        "subtotal": str(subtotal),
        "discount": str(discount),
        "total": str(subtotal - discount),
    }
