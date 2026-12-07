# Scheduler operations notes

- `logs/scheduler.log` is the cluster scheduler's log for October and November 2026 (UTC).
- Each run of a job writes one `event=start` line and one `event=finish` line with the same `run=` id.
  The finish line's `status=` is `success` or `failed`; a run failed when its finish line says
  `status=failed`.
- Jobs with `retry_on_failure = yes` get one automatic retry 30 minutes after a failure. A retry is a
  separate run with its own run id.
- `event=notify_failed` lines mean the result e-mail could not be sent. They say nothing about whether
  the run itself failed.
- Job definitions are in `config/jobs.ini`.
