# Listening analytics: how we count

- `analytics/plays.csv` has one row per play. `started_at` is in UTC.
- A play counts toward listening time only if `seconds_listened` is at least 60. Shorter plays are
  previews and skips.
- `feedcheck-bot` is our own feed health checker, not a listener. Leave all of its plays out.
- A play belongs to the calendar month (UTC) in which it started, even if it ran past midnight.
- Listening time is the sum of `seconds_listened` over counted plays.
