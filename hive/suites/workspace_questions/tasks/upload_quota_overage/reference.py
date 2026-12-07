"""Reference answer for upload_quota_overage: run with the task's files/ tree as the working directory.

Per notes/billing-policy.md and notes/pipeline-known-issues.md: count every October 2026 (UTC)
`put` by event timestamp across all usage files, skip svc- logins, keep deactivated users, ignore
deletes, compare each team's total with its plan's quota in GiB, and add up the positive overages.
"""

import configparser
import csv
import json
from pathlib import Path

GIB = 1024**3

teams = {team["id"]: team for team in json.loads(Path("directory/teams.json").read_text(encoding="utf-8"))["teams"]}
plans = configparser.ConfigParser()
plans.read("billing/plans.ini", encoding="utf-8")
with open("directory/users.csv", newline="", encoding="utf-8") as handle:
    users = {row["user_id"]: row for row in csv.DictReader(handle)}

uploaded = dict.fromkeys(teams, 0)
for usage_file in sorted(Path("usage").glob("*.jsonl")):
    for line in usage_file.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        user = users[event["user"]]
        if event["op"] != "put" or user["login"].startswith("svc-") or not event["ts"].startswith("2026-10-"):
            continue
        uploaded[user["team_id"]] += event["bytes"]

overage = 0
for team_id, total in uploaded.items():
    quota = int(plans[teams[team_id]["plan"]]["monthly_upload_quota_gib"]) * GIB
    overage += max(0, total - quota)
print(overage // GIB)
