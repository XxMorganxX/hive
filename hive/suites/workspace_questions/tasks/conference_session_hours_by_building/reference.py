"""Reference answer for conference_session_hours_by_building: run with the task's files/ tree as the working directory.

Lakeview's rooms come from venue/rooms.csv. Per notes/organizer-notes.md, day 2 is the local date
2026-11-12, session starts are UTC and local time is UTC-6, and cancelled sessions are left out.
"""

import csv
import json
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

LOCAL_TIME = timezone(timedelta(hours=-6))
DAY_TWO = "2026-11-12"

with open("venue/rooms.csv", newline="", encoding="utf-8") as handle:
    lakeview_rooms = {row["room_id"] for row in csv.DictReader(handle) if row["building"] == "Lakeview"}

minutes = 0
for session in json.loads(Path("program/sessions.json").read_text(encoding="utf-8"))["sessions"]:
    start = datetime.strptime(session["start_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if (
        session["room"] in lakeview_rooms
        and session["status"] != "cancelled"
        and start.astimezone(LOCAL_TIME).date().isoformat() == DAY_TWO
    ):
        minutes += session["duration_min"]
print((Decimal(minutes) / 60).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
