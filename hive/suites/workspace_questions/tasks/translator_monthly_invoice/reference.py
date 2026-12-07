"""Reference answer for translator_monthly_invoice: run with the task's files/ tree as the working directory.

Ines Moreau's id and per-pair rates come from vendors/translators.json. Per notes/billing-terms.md,
jobs delivered in November 2026 that were not cancelled are billed with new words at 100%, fuzzy
matches at 60% and repeated words at 25% of the rate, rounded to the cent at the end.
"""

import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

FUZZY_SHARE = Decimal("0.60")
REPEATED_SHARE = Decimal("0.25")

translators = json.loads(Path("vendors/translators.json").read_text(encoding="utf-8"))["translators"]
translator = next(entry for entry in translators if entry["name"] == "Ines Moreau")
rates = {pair: Decimal(str(rate)) for pair, rate in translator["rates_eur_per_word"].items()}

total = Decimal(0)
with open("jobs.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if row["translator_id"] != translator["id"] or row["status"] == "cancelled":
            continue
        if not row["delivered_on"].startswith("2026-11-"):
            continue
        words = int(row["new_words"]) + FUZZY_SHARE * int(row["fuzzy_words"]) + REPEATED_SHARE * int(row["repeated_words"])
        total += rates[row["language_pair"]] * words
print(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
