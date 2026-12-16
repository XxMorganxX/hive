"""Quotes for custom team merchandise (shirts, mugs, pens, ...)."""

from pricing import line_price


def quote_order(catalog: dict, lines: list[list]) -> dict:
    """Price an order.

    catalog: {product: tiers}, with tiers as described in pricing.tier_price.
    lines:   [[product, quantity], ...], quantity a whole number of at least 1.
             Each line is priced on its own (see pricing.line_price), even when
             two lines are for the same product.

    Returns {"lines": [[product, quantity, cents], ...] for the priced lines in order,
             "total_cents": the sum of the priced lines,
             "unknown": the products not in the catalog, in order, which are not priced}.
    """
    priced, unknown = [], []
    for product, quantity in lines:
        tiers = catalog.get(product)
        if tiers is None:
            unknown.append(product)
            continue
        priced.append([product, quantity, line_price(tiers, quantity)])
    return {"lines": priced, "total_cents": sum(cents for _, _, cents in priced), "unknown": unknown}
