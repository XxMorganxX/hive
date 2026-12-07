"""Reference answer for tenant_storage_quota_total: run with the task's files/ tree as the working directory.

Per notes/quota-policy.md: skip closed tenants; a tenant's quota is its override's storage_gb,
or storage_tb x 1000, or else its tier's storage_gb from quotas/tiers.ini (with [DEFAULT]
filling gaps). Overrides for unknown tenant ids are ignored. Sum in GB.
"""

import configparser
import csv

tiers = configparser.ConfigParser()
tiers.read("quotas/tiers.ini", encoding="utf-8")
overrides = configparser.ConfigParser(default_section="__no_defaults__")
overrides.read("quotas/tenant-overrides.ini", encoding="utf-8")

total = 0
with open("tenants/tenants.csv", newline="", encoding="utf-8") as handle:
    for tenant in csv.DictReader(handle):
        if tenant["status"] == "closed":
            continue
        section = f"tenant:{tenant['tenant_id']}"
        override = overrides[section] if overrides.has_section(section) else {}
        if "storage_gb" in override:
            total += int(override["storage_gb"])
        elif "storage_tb" in override:
            total += int(override["storage_tb"]) * 1000
        else:
            total += tiers.getint(tenant["tier"], "storage_gb")
print(total)
