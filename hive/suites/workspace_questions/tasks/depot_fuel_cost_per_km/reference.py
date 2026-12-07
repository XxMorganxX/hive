"""Reference answer for depot_fuel_cost_per_km: run with the task's files/ tree as the working directory.

Per notes/fleet-reporting.md: Bristol is each vehicle's home_depot; October 2026 trips converted to
km by the vehicle's odometer_unit; October fuel purchases converted to euros at the purchase
month's rate; cost / km x 100, rounded at the end.
"""

import csv
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

DEPOT, MONTH = "Bristol", "2026-10"
# The conversion factor is read from the notes, so the reference uses only what the agent sees.
KM_PER_MILE = Decimal(re.search(r"1 mi = ([\d.]+) km", Path("notes/fleet-reporting.md").read_text(encoding="utf-8")).group(1))


def rows(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


vehicles = {row["vehicle_id"]: row for row in rows("fleet/vehicles.csv") if row["home_depot"] == DEPOT}
eur_per_unit = {(row["month"], row["currency"]): Decimal(row["eur_per_unit"]) for row in rows("finance/fx_monthly.csv")}

kilometres = Decimal(0)
for trip in rows("fleet/trips.csv"):
    if trip["vehicle_id"] in vehicles and trip["trip_date"].startswith(MONTH + "-"):
        distance = Decimal(trip["distance"])
        kilometres += distance * KM_PER_MILE if vehicles[trip["vehicle_id"]]["odometer_unit"] == "mi" else distance

cost = Decimal(0)
for purchase in rows("fleet/fuel_purchases.csv"):
    if purchase["vehicle_id"] in vehicles and purchase["purchased_at"].startswith(MONTH + "-"):
        cost += Decimal(purchase["amount"]) * eur_per_unit[(purchase["purchased_at"][:7], purchase["currency"])]

print((cost / kilometres * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
