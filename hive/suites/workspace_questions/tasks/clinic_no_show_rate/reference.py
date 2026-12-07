"""Reference answer for clinic_no_show_rate: run with the task's files/ tree as the working directory.

Dermatology's clinicians come from staff/clinicians.json. Per notes/reporting-definitions.md,
November 2026 appointments are counted with cancellations left out and `attended` arrivals more
than 15 minutes late counted as no-shows.
"""

import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

LATE_LIMIT_MINUTES = 15

clinicians = json.loads(Path("staff/clinicians.json").read_text(encoding="utf-8"))["clinicians"]
dermatology = {clinician["id"] for clinician in clinicians if clinician["department"] == "Dermatology"}

no_shows = attended = 0
with open("scheduling/appointments.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if row["clinician_id"] not in dermatology or not row["date"].startswith("2026-11-"):
            continue
        if row["status"] == "no_show":
            no_shows += 1
        elif row["status"] == "attended":
            late = int(row["late_minutes"]) if row["late_minutes"] else 0
            if late > LATE_LIMIT_MINUTES:
                no_shows += 1
            else:
                attended += 1
rate = Decimal(100 * no_shows) / Decimal(no_shows + attended)
print(rate.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
