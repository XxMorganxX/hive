"""Reference answer for electricity_account_charge: run with the task's files/ tree as the working directory.

The account's meters, multipliers and exchange come from billing/accounts.json; its tariff's blocks
and service charge from notes/tariffs.md. Per notes/metering.md, actual readings replace estimates
for the same date, and each meter's October 2026 usage runs from its last September reading (or
its initial register, for a meter installed in October) to its last October reading.
"""

from __future__ import annotations

import csv
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ACCOUNT_NAME = "Linden Street Laundry"
MONTH, PREVIOUS_MONTH = "2026-10", "2026-09"

account = next(entry for entry in json.loads(Path("billing/accounts.json").read_text(encoding="utf-8"))["accounts"] if entry["name"] == ACCOUNT_NAME)

# Tariff blocks: (size in kWh or None for "everything above", rate), then the service charge.
tariffs = Path("notes/tariffs.md").read_text(encoding="utf-8")
section = tariffs.split(f"## {account['tariff']}\n", 1)[1].split("\n## ", 1)[0]
blocks = []
for description, rate in re.findall(r"^\| \d+ \| (.+?) \| ([\d.]+) USD/kWh \|$", section, re.MULTILINE):
    size = re.match(r"(?:first|next) ([\d,]+) kWh", description)
    blocks.append((Decimal(size.group(1).replace(",", "")) if size else None, Decimal(rate)))
service_charge = Decimal(re.search(r"service charge of ([\d.]+) USD", section).group(1))

# One reading per meter and date: an actual reading replaces an estimate.
readings: dict[tuple[str, str], tuple[str, Decimal]] = {}
with open("meters/readings.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        key = (row["meter_id"], row["read_on"])
        if key not in readings or row["reading_type"] == "actual":
            readings[key] = (row["reading_type"], Decimal(row["register"]))


def last_reading(meter_id: str, month: str) -> Decimal | None:
    days = sorted(day for meter, day in readings if meter == meter_id and day.startswith(month + "-"))
    return readings[(meter_id, days[-1])][1] if days else None


kwh = Decimal(0)
for meter in account["meters"]:
    end = last_reading(meter["meter_id"], MONTH)
    if end is None:
        continue
    start = last_reading(meter["meter_id"], PREVIOUS_MONTH)
    if meter["installed"].startswith(MONTH) or start is None:
        start = Decimal(str(meter["initial_register"]))
    kwh += (end - start) * meter["multiplier"]

charge, remaining = service_charge, kwh
for size, rate in blocks:
    used = remaining if size is None else min(remaining, size)
    charge += used * rate
    remaining -= used
print(charge.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
