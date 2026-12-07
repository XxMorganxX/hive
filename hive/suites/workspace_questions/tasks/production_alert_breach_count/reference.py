"""Reference answer for production_alert_breach_count: run with the task's files/ tree as the working directory.

Per docs/alerting.md: each production host's thresholds are alerts/base.toml, then
alerts/environments/production.json, then its table in alerts/hosts.toml. Every metric value in
the samples strictly above its threshold is one breach; p99_latency_s is seconds against a
threshold in milliseconds. Decimal keeps the exact-equality cases exact.
"""

import csv
import json
import tomllib
from decimal import Decimal
from pathlib import Path


def decimals(table):
    return {key: Decimal(str(value)) for key, value in table.items()}


base = decimals(tomllib.loads(Path("alerts/base.toml").read_text(encoding="utf-8"))["thresholds"])
host_tables = tomllib.loads(Path("alerts/hosts.toml").read_text(encoding="utf-8")).get("hosts", {})
with open("inventory/hosts.csv", newline="", encoding="utf-8") as handle:
    environment_of = {row["host"]: row["environment"] for row in csv.DictReader(handle)}


def thresholds(host):
    environment = environment_of[host]
    result = dict(base)
    env_file = Path(f"alerts/environments/{environment}.json")
    result.update(decimals(json.loads(env_file.read_text(encoding="utf-8")).get("thresholds", {})))
    result.update(decimals(host_tables.get(host, {}).get("thresholds", {})))
    return result


count = 0
with open("metrics/samples-2026-11-20.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        if environment_of[row["host"]] != "production":
            continue
        limits = thresholds(row["host"])
        for metric, limit in limits.items():
            if metric == "p99_latency_ms":
                value = Decimal(row["p99_latency_s"]) * 1000
            else:
                value = Decimal(row[metric])
            count += value > limit
print(count)
