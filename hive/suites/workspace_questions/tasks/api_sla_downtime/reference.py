"""Reference answer for api_sla_downtime: run with the task's files/ tree as the working directory.

Build each probe's API down intervals from its state-change lines, intersect the two probes,
remove done API maintenance windows, clip to October 2026 UTC, and print whole minutes (floor).
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

MONTH_START = datetime(2026, 10, 1, tzinfo=timezone.utc)
MONTH_END = datetime(2026, 11, 1, tzinfo=timezone.utc)


def to_intervals(changes):
    intervals, down_since = [], None
    for at, state in sorted(changes):
        if state == "down" and down_since is None:
            down_since = at
        elif state == "up" and down_since is not None:
            intervals.append((down_since, at))
            down_since = None
    assert down_since is None, "a probe log ends with the API down"
    return intervals


us_changes = []
for line in Path("monitoring/probe-us.log").read_text(encoding="utf-8").splitlines():
    parts = line.split()
    fields = dict(part.split("=", 1) for part in parts[2:] if "=" in part)
    if fields.get("target") == "api" and "state" in fields:
        us_changes.append((datetime.fromisoformat(parts[0].replace("Z", "+00:00")), fields["state"]))
eu_changes = []
for line in Path("monitoring/probe-eu.jsonl").read_text(encoding="utf-8").splitlines():
    record = json.loads(line)
    if record.get("target") == "api" and record["event"] in ("down", "up"):
        eu_changes.append((datetime.fromtimestamp(record["ts"], tz=timezone.utc), record["event"]))

both = []
for a_start, a_end in to_intervals(us_changes):
    for b_start, b_end in to_intervals(eu_changes):
        start, end = max(a_start, b_start, MONTH_START), min(a_end, b_end, MONTH_END)
        if start < end:
            both.append((start, end))

with open("ops/maintenance.csv", newline="", encoding="utf-8") as handle:
    windows = [
        (datetime.fromisoformat(row["start_utc"].replace("Z", "+00:00")), datetime.fromisoformat(row["end_utc"].replace("Z", "+00:00")))
        for row in csv.DictReader(handle)
        if row["target"] == "api" and row["status"] == "done"
    ]

seconds = 0.0
for start, end in both:
    seconds += (end - start).total_seconds()
    for w_start, w_end in windows:
        overlap = (min(end, w_end) - max(start, w_start)).total_seconds()
        seconds -= max(0.0, overlap)
print(int(seconds // 60))
