# Metering notes

- `meters/readings.csv` holds each meter's cumulative register, read at the end of the day in
  `read_on`. Registers only go up.
- The register is in meter units, not always kWh. kWh = register difference x the meter's
  `multiplier` in `billing/accounts.json`. Current-transformer meters have multipliers above 1.
- A meter's usage for a month is its last reading in that month minus its last reading in the
  previous month.
- Some readings are `estimated`. When a meter has both an estimated and an actual reading for
  the same date, the actual reading replaces the estimate; use only the actual one.
- An account's usage for a month is the sum over every meter that served it during the month.
- Meter exchanges: on the exchange date the old meter's final reading is taken and the new meter
  is installed with the register shown as `initial_register` in `billing/accounts.json`. The old
  meter's usage for the month is its final reading minus its last reading of the previous month.
  The new meter's usage is its last reading of the month minus its `initial_register`.
