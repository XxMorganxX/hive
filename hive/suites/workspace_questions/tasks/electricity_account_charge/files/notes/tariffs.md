# Tariffs (effective 2026-07-01)

Each account's tariff is named in `billing/accounts.json`. Charges are per account per calendar
month. Energy is charged in blocks: each block's rate applies only to the kWh that fall inside it.

## commercial

| Block | kWh in the month | Rate |
|---|---|---|
| 1 | first 1,000 kWh | 0.142 USD/kWh |
| 2 | next 4,000 kWh (above 1,000 up to 5,000) | 0.118 USD/kWh |
| 3 | everything above 5,000 kWh | 0.097 USD/kWh |

Plus a fixed service charge of 32.00 USD per account per month.

## residential

| Block | kWh in the month | Rate |
|---|---|---|
| 1 | first 600 kWh | 0.131 USD/kWh |
| 2 | everything above 600 kWh | 0.162 USD/kWh |

Plus a fixed service charge of 11.50 USD per account per month.

Round the month's charge to the cent at the end.
