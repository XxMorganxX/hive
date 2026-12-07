"""Monthly sales summary built from the shop's order export."""

from parsing import parse_export

REQUIRED_COLUMNS = ("order_id", "product", "quantity", "unit_price")


def _to_quantity(text: str) -> int | None:
    try:
        quantity = int(text)
    except ValueError:
        return None
    return quantity if quantity > 0 else None


def _to_price(text: str) -> float | None:
    try:
        price = float(text)
    except ValueError:
        return None
    return price if price >= 0 else None


def summarize(csv_text: str) -> dict:
    """Total quantity and revenue per product in an order export.

    The export is CSV with a header row naming at least the REQUIRED_COLUMNS, in any
    order. Each later row is one order line. A row is skipped, and counted in
    "skipped", when it has the wrong number of fields, a quantity that is not a
    positive integer, or a unit price that is not a non-negative number. Blank lines
    are ignored and not counted.

    Returns:
        {
            "orders": number of distinct order ids among the rows that were used,
            "skipped": number of rows skipped,
            "products": {product name: {"quantity": int, "revenue": float}, ...},
        }
    where revenue is the sum of quantity * unit_price for that product, rounded to
    cents once, at the end.
    """
    header, rows = parse_export(csv_text)
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        raise ValueError(f"export is missing column(s): {', '.join(missing)}")

    order_ids: set[str] = set()
    skipped = 0
    totals: dict[str, dict[str, float]] = {}
    for row in rows:
        if len(row) != len(header):
            skipped += 1
            continue
        record = dict(zip(header, row))
        quantity = _to_quantity(record["quantity"])
        price = _to_price(record["unit_price"])
        if quantity is None or price is None:
            skipped += 1
            continue
        order_ids.add(record["order_id"])
        product = totals.setdefault(record["product"], {"quantity": 0, "revenue": 0.0})
        product["quantity"] += quantity
        product["revenue"] += quantity * price

    products = {
        name: {"quantity": int(values["quantity"]), "revenue": round(values["revenue"], 2)}
        for name, values in sorted(totals.items())
    }
    return {"orders": len(order_ids), "skipped": skipped, "products": products}
