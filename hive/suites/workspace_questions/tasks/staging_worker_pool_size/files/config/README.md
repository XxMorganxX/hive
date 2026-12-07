# ledger-sync configuration

The service picks its configuration when it boots:

1. `default.json` is loaded first.
2. The file named after the `NODE_ENV` environment variable is loaded next
   (`staging.json`, `production.json` or `test.json`) and merged on top of the defaults.

Merging is deep: nested objects are merged key by key, so an environment file only needs the
keys it changes. Any other value (a number, a string, a list) in the environment file replaces
the default outright.
