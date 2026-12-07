"""Reference answer for carrier_shipped_weight_kg: run with the task's files/ tree as the working directory.

Per logistics/NOTES.md: every code whose carrier_name is Northwind Freight, March 2026 by shipped_on,
cancelled shipments dropped, lb converted at the factor the notes give, rounded to 0.1 kg at the end.
"""

import csv
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

# The conversion factor is read from the notes, so the reference uses only what the agent sees.
KG_PER_LB = Decimal(re.search(r"1 lb = ([\d.]+) kg", Path("logistics/NOTES.md").read_text(encoding="utf-8")).group(1))

with open("logistics/carriers.csv", newline="", encoding="utf-8") as handle:
    codes = {row["carrier_code"] for row in csv.DictReader(handle) if row["carrier_name"] == "Northwind Freight"}

total = Decimal(0)
with open("logistics/shipments.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if row["carrier_code"] not in codes or not row["shipped_on"].startswith("2026-03-") or row["status"] == "cancelled":
            continue
        weight = Decimal(row["weight"])
        total += weight * KG_PER_LB if row["weight_unit"] == "lb" else weight
print(total.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
