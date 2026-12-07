"""Reference answer for incident_error_count: run with the task's files/ tree as the working directory.

The window comes from deploys.csv (the payments 2.14.0 deploy until the next payments deploy),
the log tag from config/services.toml, and the count from both rotated log files.
"""

import csv
import tomllib
from datetime import datetime
from pathlib import Path


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


with open("deploys.csv", newline="", encoding="utf-8") as handle:
    deploys = sorted(
        (parse_time(row["deployed_at_utc"]), row["version"])
        for row in csv.DictReader(handle)
        if row["service"] == "payments"
    )
start_index = next(index for index, (_, version) in enumerate(deploys) if version == "2.14.0")
start, end = deploys[start_index][0], deploys[start_index + 1][0]

tag = tomllib.loads(Path("config/services.toml").read_text(encoding="utf-8"))["services"]["payments"]["log_tag"]

count = 0
for log in sorted(Path("logs").glob("app.log*")):
    for line in log.read_text(encoding="utf-8").splitlines():
        timestamp, line_tag, level, _ = line.split(" ", 3)
        if line_tag == tag and level == "ERROR" and start <= parse_time(timestamp) < end:
            count += 1
print(count)
