"""Price a print order.

An order is a list of lines; each line is a dict {"stock": name,
"sheets": n} with n >= 1, and the same stock may appear on several lines.
Prices follow the catalogue (see catalog.py): each line costs its sheets
times its family's rate, and there is a one-off setup charge for every
distinct stock in the order.
"""

from catalog import SETUP_CENTS_PER_STOCK, STOCK_FAMILY, rate_for


def quote_order(lines):
    """Return {"lines": [cents per line, in order], "setup": cents, "total": cents}.

    Raises ValueError for a stock that is not in the catalogue.
    """
    for line in lines:
        if line["stock"] not in STOCK_FAMILY:
            raise ValueError(f"unknown stock: {line['stock']}")

    family_sheets = {}
    for line in lines:
        family = STOCK_FAMILY[line["stock"]]
        family_sheets[family] = family_sheets.get(family, 0) + line["sheets"]

    line_cents = []
    for line in lines:
        family = STOCK_FAMILY[line["stock"]]
        rate = rate_for(family, family_sheets[family])
        line_cents.append(line["sheets"] * rate)

    distinct_stocks = {line["stock"] for line in lines}
    setup = SETUP_CENTS_PER_STOCK * len(distinct_stocks)
    return {"lines": line_cents, "setup": setup, "total": sum(line_cents) + setup}
