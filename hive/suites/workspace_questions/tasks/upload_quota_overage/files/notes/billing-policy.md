# Billing policy for upload quotas

- A team's monthly upload quota comes from its plan (`billing/plans.ini`).
- Every `put` in the month counts toward the quota at its full size. Deleting data later in the
  month does not give quota back.
- Uploads made by service accounts do not count toward any quota. Service accounts are the
  logins that start with `svc-`.
- Uploads by deactivated users still count: they were active when they uploaded.
- A month is a calendar month in UTC.
- A team's overage is the amount it uploaded beyond its quota; a team under quota has none.
