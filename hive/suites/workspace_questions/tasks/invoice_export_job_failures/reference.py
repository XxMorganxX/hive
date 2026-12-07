"""Reference answer for invoice_export_job_failures: run with the task's files/ tree as the working directory.

Look up the invoice-export job's id in config/jobs.ini, then count that job's finish lines with
status=failed in logs/scheduler.log (retries are runs too; notify_failed lines are not failures).
"""

import configparser
from pathlib import Path

jobs = configparser.ConfigParser()
jobs.read("config/jobs.ini", encoding="utf-8")
job_id = jobs["invoice-export"]["id"]

count = 0
for line in Path("logs/scheduler.log").read_text(encoding="utf-8").splitlines():
    fields = dict(part.split("=", 1) for part in line.split()[3:] if "=" in part)
    if fields.get("job") == job_id and fields.get("event") == "finish" and fields.get("status") == "failed":
        count += 1
print(count)
