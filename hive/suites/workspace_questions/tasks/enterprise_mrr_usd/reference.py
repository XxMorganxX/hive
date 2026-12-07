"""Reference answer for enterprise_mrr_usd: run with the task's files/ tree as the working directory.

Per notes/mrr-definition.md: subscriptions active on 2026-09-30 (started_on <= date < ended_on or
no ended_on), on non-internal accounts whose CRM segment is Enterprise; seats x price_per_seat,
annual prices divided by 12, converted with usd_per_unit, rounded at the end.
"""

import csv
from decimal import ROUND_HALF_UP, Decimal

REPORT_DATE = "2026-09-30"


def rows(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


accounts = {row["account_id"]: row for row in rows("crm/accounts.csv")}
plans = {row["plan_code"]: row for row in rows("billing/plans.csv")}
usd_per_unit = {row["currency"]: Decimal(row["usd_per_unit"]) for row in rows("finance/fx_rates.csv")}

total = Decimal(0)
for sub in rows("billing/subscriptions.csv"):
    account, plan = accounts[sub["account_id"]], plans[sub["plan_code"]]
    if account["segment"] != "Enterprise" or account["is_internal"] == "yes":
        continue
    if not (sub["started_on"] <= REPORT_DATE and (not sub["ended_on"] or sub["ended_on"] > REPORT_DATE)):
        continue
    monthly = Decimal(sub["seats"]) * Decimal(plan["price_per_seat"])
    if plan["billing_period"] == "annual":
        monthly /= 12
    total += monthly * usd_per_unit[plan["currency"]]
print(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
