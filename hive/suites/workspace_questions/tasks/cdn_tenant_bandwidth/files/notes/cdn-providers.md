# CDN providers

We serve customer traffic through two CDN providers. Each tenant's traffic goes to the hostnames
listed for it in `config/tenants.json`; `status.cdn-ops.example` is our own status page and belongs to no
tenant.

## Alpha

- Log lines: `<timestamp UTC> <hostname> <method> <path> <status> <bytes sent>`.
- The last field is the number of **bytes** sent.
- Each monthly log file runs to the end of its month, and also starts with the last three hours
  of the previous month, because the rotation job copies a three-hour overlap into the new file.

## Beta

- Monthly CSV export. `timestamp_utc` is UTC.
- The `sent` column is in **KiB** (1 KiB = 1,024 bytes), rounded to one decimal place.
- Exports are pulled two days after month end and include those two days of traffic as well.

## Billing

Bandwidth is billed per tenant per calendar month in UTC, counting every response's bytes sent
whatever its status.
