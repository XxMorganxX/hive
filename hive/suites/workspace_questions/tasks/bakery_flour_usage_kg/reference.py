"""Reference answer for bakery_flour_usage_kg: run with the task's files/ tree as the working directory.

Flour per full batch comes from recipes.json; November's batches from production/2026-11.csv,
with every line 2 batch counted as half a batch per notes/production-notes.md.
"""

import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HALF_BATCH_LINE = "2"

recipes = json.loads(Path("recipes.json").read_text(encoding="utf-8"))["recipes"]
flour_per_batch = {recipe["id"]: Decimal(recipe["ingredients"]["flour_g"]) for recipe in recipes}

grams = Decimal(0)
with open("production/2026-11.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        batches = Decimal(row["batches"]) * (Decimal("0.5") if row["line"] == HALF_BATCH_LINE else 1)
        grams += flour_per_batch[row["recipe_id"]] * batches
print((grams / 1000).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
