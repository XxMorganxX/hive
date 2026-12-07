"""Reference answer for orders_without_customer_record: run with the task's files/ tree as the working directory.

Per crm/README.md: follow merged_customers.csv from each order's customer id until the id stops
changing, then count the orders whose final id is not in customers.csv.
"""

import csv

with open("crm/customers.csv", newline="", encoding="utf-8") as handle:
    existing = {row["customer_id"] for row in csv.DictReader(handle)}

with open("crm/merged_customers.csv", newline="", encoding="utf-8") as handle:
    merged_into = {row["old_customer_id"]: row["merged_into"] for row in csv.DictReader(handle)}


def resolve(customer_id: str) -> str:
    seen = set()
    while customer_id in merged_into and customer_id not in seen:
        seen.add(customer_id)
        customer_id = merged_into[customer_id]
    return customer_id


with open("sales/orders.csv", newline="", encoding="utf-8") as handle:
    print(sum(1 for row in csv.DictReader(handle) if resolve(row["customer_id"]) not in existing))
