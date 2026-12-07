# Availability policy for the public API

We report API availability per calendar month in UTC.

- Two external probes check the API and the website: `probe-us` and `probe-eu` (named `eu-west`
  in its own log). Each probe writes a line when it sees a target go down and another when the
  target comes back up; between those two lines that probe considers the target down.
- The API counts as **down only while both probes see it down at the same time**. When just one
  probe fails, the trouble is in the network near that probe, not in the API.
- Planned maintenance for the API (`ops/maintenance.csv`, target `api`) is not downtime. Only
  windows with status `done` took place; cancelled windows don't excuse anything. Maintenance on
  other targets does not affect the API.
- An outage that crosses a month boundary is split at the boundary: each month counts only the
  part inside it.
