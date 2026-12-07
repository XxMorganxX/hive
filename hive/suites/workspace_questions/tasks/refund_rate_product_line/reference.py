"""Reference answer for refund_rate_product_line: run with the task's files/ tree as the working directory.

Per notes/returns-analysis.md: Q3 2026 orders by ordered_on; Outdoor gross sales are qty x
unit_price on those orders; Outdoor refunds are counted once per refund_id and only when their
order is one of those Q3 orders (whatever the refund date); the rate is printed as a percentage.
"""

import csv
from decimal import ROUND_HALF_UP, Decimal

LINE = "Outdoor"


def rows(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


line_of = {row["sku"]: row["product_line"] for row in rows("catalog/products.csv")}
order_lines = rows("sales/order_lines.csv")
q3_orders = {row["order_id"] for row in order_lines if "2026-07-01" <= row["ordered_on"] <= "2026-09-30"}

sales = sum(
    Decimal(row["qty"]) * Decimal(row["unit_price"])
    for row in order_lines
    if row["order_id"] in q3_orders and line_of[row["sku"]] == LINE
)
refunds = {row["refund_id"]: row for row in rows("returns/refunds.csv")}
refunded = sum(
    Decimal(row["amount"])
    for row in refunds.values()
    if row["order_id"] in q3_orders and line_of[row["sku"]] == LINE
)
print((refunded / sales * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
