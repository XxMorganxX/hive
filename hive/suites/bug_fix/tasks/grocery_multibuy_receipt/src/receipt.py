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
    discount = Decimal("0.00")
    for line in lines:
        price = Decimal(line["price"])
        subtotal += price * line["qty"]
        if offer_for(line["sku"], offers) is not None:
            discount += price * (line["qty"] // 3)
    return {
        "subtotal": str(subtotal),
        "discount": str(discount),
        "total": str(subtotal - discount),
    }
