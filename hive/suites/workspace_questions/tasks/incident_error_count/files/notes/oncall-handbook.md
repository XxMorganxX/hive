# On-call handbook (excerpt)

- Application logs live in `logs/`. The current file is `app.log`; the previous day's file is
  rotated to `app.log.1` at 00:00 UTC.
- Every log line is: `<timestamp UTC> <log_tag> <level> <message>`. Levels are DEBUG, INFO, WARN
  and ERROR.
- Service names, ports and log tags are in `config/services.toml`.
