"""Reference answer for warehouse_stock_value: run with the task's files/ tree as the working directory.

Per inventory/README.md: value the Rotterdam rows of inventory/stock_levels.csv at each SKU's
unit_cost_usd from catalog/products.csv (not list price) and sum to the cent.
"""

import csv
from decimal import Decimal

with open("catalog/products.csv", newline="", encoding="utf-8") as handle:
    unit_cost = {row["sku"]: Decimal(row["unit_cost_usd"]) for row in csv.DictReader(handle)}

with open("inventory/stock_levels.csv", newline="", encoding="utf-8") as handle:
    total = sum(
        unit_cost[row["sku"]] * int(row["on_hand"])
        for row in csv.DictReader(handle)
        if row["warehouse"] == "Rotterdam"
    )
print(f"{total:.2f}")
