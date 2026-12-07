"""Reference answer for grant_reimbursable_expenses: run with the task's files/ tree as the working directory.

Per notes/grant-rules.md and notes/finance-faq.md: claims charged to NSF-2231 dated September or
October 2026, inside the claimant's NSF-2231 assignment (inclusive), in an allowed category,
converted to USD at the claim month's rate, with each person's meals capped at 60 USD per day.
"""

import csv
import json
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

GRANT = "NSF-2231"
MONTHS = ("2026-09", "2026-10")
ALLOWED_CATEGORIES = {"travel", "lodging", "meals", "conference_fees"}
DAILY_MEAL_CAP_USD = Decimal("60.00")

rates = json.loads(Path("finance/fx-rates.json").read_text(encoding="utf-8"))["usd_per_unit"]
staff = json.loads(Path("people/staff.json").read_text(encoding="utf-8"))["staff"]
assignments = {
    person["id"]: [(entry["from"], entry["to"]) for entry in person["grant_assignments"] if entry["grant"] == GRANT]
    for person in staff
}

total = Decimal(0)
meals_by_person_day: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
with open("finance/expenses.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        day = row["date"]
        if row["charged_to"] != GRANT or day[:7] not in MONTHS or row["category"] not in ALLOWED_CATEGORIES:
            continue
        if not any(start <= day <= end for start, end in assignments.get(row["staff_id"], [])):
            continue
        rate = Decimal(1) if row["currency"] == "USD" else Decimal(rates[day[:7]][row["currency"]])
        usd = Decimal(row["amount"]) * rate
        if row["category"] == "meals":
            meals_by_person_day[(row["staff_id"], day)] += usd
        else:
            total += usd
total += sum(min(meals, DAILY_MEAL_CAP_USD) for meals in meals_by_person_day.values())
print(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
