"""Multi-buy offers.

An offer is a named set of products sold as "3 for 2". All units in the
basket of every product in the offer count together, whichever product they
are. To decide which units are free, list those units from the dearest unit
price to the cheapest (units at the same price keep the order of the basket's
lines), and split the list into consecutive groups of three from the start.
In each complete group the last unit, the cheapest of the three, is free.
Units left over after the last complete group are paid in full.

So seven units priced 5, 5, 4, 3, 3, 2, 1 make the groups (5, 5, 4) and
(3, 3, 2), and the units at 4 and 2 are free, 6 off in all.
"""


def offer_for(sku, offers):
    """Name of the offer that ``sku`` belongs to, or None.

    ``offers`` maps an offer name to the list of SKUs in it; a SKU is in at
    most one offer.
    """
    for name, skus in offers.items():
        if sku in skus:
            return name
    return None
