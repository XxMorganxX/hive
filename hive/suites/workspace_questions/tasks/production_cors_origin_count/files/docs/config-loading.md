# How the API gateway loads its configuration

The gateway builds one configuration object at startup from up to three JSON files, in this
order. Each file is merged on top of the result so far, so later files win.

1. `config/base.json`: the shared defaults.
2. `config/<env>.json`: the environment's own settings (`production`, `staging`).
3. `config/overrides/<env>.json`: short-lived overrides that the on-call engineer can ship
   without a full release. They are reviewed and folded back into `<env>.json` at the end of
   each sprint.

## Merge rules

- Objects are merged key by key, at every level of nesting.
- Any other value replaces the earlier one. That includes lists: a list in a later file
  replaces the whole list built so far; it is not combined with it.
- To add to a list instead of replacing it, a later file writes the key with a trailing `+`,
  for example `"allowed_headers+": ["X-Debug"]`. The entries are appended to the list built so
  far, and the result is stored under the plain key name.
