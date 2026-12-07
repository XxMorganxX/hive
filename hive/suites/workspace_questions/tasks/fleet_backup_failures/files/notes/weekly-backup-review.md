# Weekly backup review

The review covers the week from Monday 9 November 2026 00:00 UTC up to, but not including,
Monday 16 November 2026 00:00 UTC.

- Count every production backup run that failed. A run belongs to the week its **end** line falls
  in, measured in UTC.
- A failed run that is retried later is still a failed run; the retry is a separate run.
- Each host writes its own log format, and not all of them log in UTC:
  - `pg-main` and `pg-staging` (pgbackrest): ISO timestamps in UTC; a run ends with an
    `event=end` line, and failed runs say `status=failed`.
  - `files-eu` (restic): local time with its UTC offset, e.g. `09/Nov/2026:01:30:00 +0100`; a run
    ends with `snapshot finished`, and failed runs say `status=error`.
  - `files-us` (backup-agent): Unix epoch seconds (UTC); a run ends with `phase=end`, and failed
    runs say `result=error`.
