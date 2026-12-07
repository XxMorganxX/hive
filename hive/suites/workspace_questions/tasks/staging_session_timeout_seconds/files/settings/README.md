# Settings

The portal reads its settings when it starts:

1. `base.toml` is loaded first. It holds every setting with its default value.
2. The file named after the value of `ATLAS_ENV`, `<ATLAS_ENV>.toml`, is loaded next. A key
   set there replaces the same key, in the same table, from `base.toml`. Keys it does not set
   keep their base value.

Each deployment sets its own `ATLAS_ENV`; the values are in `deploy/environments.csv`. The
`ATLAS_ENV` values are older than the deployment names, so the two do not always match.

No other files are read, and there are no environment-variable overrides.
