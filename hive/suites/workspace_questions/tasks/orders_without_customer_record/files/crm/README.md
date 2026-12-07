# CRM exports

- `customers.csv` holds every customer account that exists today.
- When two accounts turn out to be the same person, support merges them. The old id is removed
  from `customers.csv` and a row is added to `merged_customers.csv` saying which account it was
  merged into. Orders placed under an old id belong to the account it was merged into. That
  account may itself have been merged later, so keep following `merged_into` until you reach an
  id that is in `customers.csv`.
- Accounts can also be deleted on request. A deleted account is removed from `customers.csv`;
  merge rows that point at it are left as they were.
