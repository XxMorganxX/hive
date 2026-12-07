"""Reference answer for webhook_exhausted_deliveries: run with the task's files/ tree as the working directory.

Read max_attempts from config/webhooks.toml, collect the distinct (attempt, status) pairs of every
event across all daily logs (duplicate lines collapse), and count events with no 2xx attempt whose
failed attempts cover every number from 1 to max_attempts.
"""

import tomllib
from collections import defaultdict
from pathlib import Path

max_attempts = tomllib.loads(Path("config/webhooks.toml").read_text(encoding="utf-8"))["delivery"]["max_attempts"]

attempts = defaultdict(dict)
for log in sorted(Path("logs").glob("webhooks-*.log")):
    for line in log.read_text(encoding="utf-8").splitlines():
        if " delivery " not in line:
            continue
        fields = dict(part.split("=", 1) for part in line.split() if "=" in part)
        attempts[fields["event"]][int(fields["attempt"])] = fields["status"]

exhausted = 0
for statuses in attempts.values():
    succeeded = any(status.startswith("2") for status in statuses.values())
    if not succeeded and set(statuses) >= set(range(1, max_attempts + 1)):
        exhausted += 1
print(exhausted)
