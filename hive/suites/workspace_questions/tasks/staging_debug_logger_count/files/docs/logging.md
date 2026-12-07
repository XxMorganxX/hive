# Logging configuration

The service builds its logging setup from `logging/base.json` and then the file for its
environment (`logging/staging.json` or `logging/production.json`).

## Merging

- The environment file is merged into the base file. Objects are merged key by key, so
  `{"loggers": {"app.db": {"level": "ERROR"}}}` changes only the level of `app.db` and keeps
  its handlers.
- A value of `null` deletes that key from the merged result. Setting a logger to `null`
  removes its whole entry.

## Effective level of a logger

- A logger whose entry has a `level` logs at that level.
- A logger with no `level` in its merged entry, or whose entry was removed, logs at the
  root level, `root.level` after merging. Loggers do not take a level from a parent logger
  (for example `app.db.migrations` does not inherit from `app.db`); they fall back to the root
  only.
