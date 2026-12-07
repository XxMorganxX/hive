"""Reference answer for regional_invoice_total_eur: run with the task's files/ tree as the working directory.

Per notes/finance-reporting.md: Q3 2026 invoices by issued_on, Nordic customers by CRM country,
void invoices dropped, each converted at its currency's 2026-Q3 eur_per_unit rate, rounded at the end.
"""

import csv
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

notes = Path("notes/finance-reporting.md").read_text(encoding="utf-8")
nordic_line = next(line for line in notes.splitlines() if "Nordics:" in line)
nordic = set(re.findall(r"\(([A-Z]{2})\)", nordic_line))

with open("crm/customers.csv", newline="", encoding="utf-8") as handle:
    country = {row["customer_id"]: row["country"] for row in csv.DictReader(handle)}

with open("finance/fx_rates.csv", newline="", encoding="utf-8") as handle:
    rate = {(row["quarter"], row["currency"]): Decimal(row["eur_per_unit"]) for row in csv.DictReader(handle)}

total = Decimal(0)
with open("billing/invoices.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if not ("2026-07-01" <= row["issued_on"] <= "2026-09-30"):
            continue
        if row["status"] == "void" or country[row["customer_id"]] not in nordic:
            continue
        total += Decimal(row["amount"]) * rate[("2026-Q3", row["currency"])]
print(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
