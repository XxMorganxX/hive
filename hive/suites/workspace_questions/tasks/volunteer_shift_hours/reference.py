"""Reference answer for volunteer_shift_hours: run with the task's files/ tree as the working directory.

Priya Raman's id comes from roster/volunteers.json; per notes/coordinator-notes.md only her
`completed` shifts dated in October 2026 count, each from its start to its end time.
"""

import csv
import json
from datetime import datetime
from pathlib import Path

volunteers = json.loads(Path("roster/volunteers.json").read_text(encoding="utf-8"))["volunteers"]
volunteer_id = next(volunteer["id"] for volunteer in volunteers if volunteer["name"] == "Priya Raman")

minutes = 0
with open("shifts.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if row["volunteer_id"] != volunteer_id or row["status"] != "completed" or not row["date"].startswith("2026-10-"):
            continue
        start = datetime.strptime(row["start"], "%H:%M")
        end = datetime.strptime(row["end"], "%H:%M")
        minutes += (end - start).seconds // 60
print(minutes / 60)
