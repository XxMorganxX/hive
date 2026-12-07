"""Reference answer for cdn_tenant_bandwidth: run with the task's files/ tree as the working directory.

Map hostnames to tenants from config/tenants.json, add alpha bytes and beta KiB x 1024 for
requests timestamped in October 2026 UTC, and print the tenant with the largest total.
"""

import csv
import json
from collections import Counter
from pathlib import Path

host_tenant = {
    host: tenant["tenant"]
    for tenant in json.loads(Path("config/tenants.json").read_text(encoding="utf-8"))["tenants"]
    for host in tenant["hosts"]
}

sent = Counter()
for log in Path("logs/cdn-alpha").iterdir():
    for line in log.read_text(encoding="utf-8").splitlines():
        timestamp, host, _, _, _, size = line.split()
        if timestamp.startswith("2026-10-") and host in host_tenant:
            sent[host_tenant[host]] += int(size)
for export in Path("logs/cdn-beta").iterdir():
    with open(export, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["timestamp_utc"].startswith("2026-10-") and row["hostname"] in host_tenant:
                sent[host_tenant[row["hostname"]]] += float(row["sent"]) * 1024

(top, top_bytes), (_, runner_up) = sent.most_common(2)
assert top_bytes > runner_up * 1.03, "the leader must be clear"
print(top)
