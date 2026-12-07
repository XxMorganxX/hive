"""Reference answer for kitchen_payroll_cost: run with the task's files/ tree as the working directory.

Per payroll/README.md: keep one row per entry_id, keep shifts dated 2026-11-02 to 2026-11-15
inclusive, and sum hours times hourly rate for Kitchen employees.
"""

import csv
import re
from decimal import Decimal
from pathlib import Path

period_line = next(line for line in Path("payroll/README.md").read_text(encoding="utf-8").splitlines() if "pay period runs" in line)
period_start, period_end = re.findall(r"\d{4}-\d{2}-\d{2}", period_line)

with open("payroll/employees.csv", newline="", encoding="utf-8") as handle:
    rate = {row["employee_id"]: Decimal(row["hourly_rate_usd"]) for row in csv.DictReader(handle) if row["department"] == "Kitchen"}

with open("payroll/timesheets.csv", newline="", encoding="utf-8") as handle:
    shifts = {row["entry_id"]: row for row in csv.DictReader(handle)}

total = sum(
    Decimal(shift["hours"]) * rate[shift["employee_id"]]
    for shift in shifts.values()
    if shift["employee_id"] in rate and period_start <= shift["work_date"] <= period_end
)
print(f"{total:.2f}")
