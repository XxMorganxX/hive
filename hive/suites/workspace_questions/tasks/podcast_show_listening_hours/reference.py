"""Reference answer for podcast_show_listening_hours: run with the task's files/ tree as the working directory.

The show's episodes come from catalog/episodes.json; per notes/analytics-notes.md a play counts
when it started in October 2026 (UTC), lasted at least 60 seconds and was not from feedcheck-bot.
"""

import csv
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

MIN_SECONDS = 60
EXCLUDED_CLIENT = "feedcheck-bot"

catalog = json.loads(Path("catalog/episodes.json").read_text(encoding="utf-8"))
show_id = next(show["id"] for show in catalog["shows"] if show["title"] == "Tidewater Tales")
episode_ids = {episode["id"] for episode in catalog["episodes"] if episode["show_id"] == show_id}

seconds = 0
with open("analytics/plays.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        listened = int(row["seconds_listened"])
        if (
            row["episode_id"] in episode_ids
            and row["started_at"].startswith("2026-10-")
            and listened >= MIN_SECONDS
            and row["client"] != EXCLUDED_CLIENT
        ):
            seconds += listened
print((Decimal(seconds) / 3600).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
