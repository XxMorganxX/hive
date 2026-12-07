# Database migrations

Migrations are applied by `migratekit` from the directory named by `script_location` in
`db/migrate.toml`. Each migration file sets `revision` to its own id and `down_revision` to the id
of the migration it builds on (`None` for the first one). The order migrations are applied in is
defined by that chain alone, not by file names or by the create dates in the docstrings: a
migration rebased onto a newer parent keeps the create date from when it was first written.
`migratekit upgrade head` applies the chain up to its head, the one migration that no other
applied migration builds on.

`db/attic/` keeps the migrations from the abandoned sharding experiment for reference. The tool
never reads that directory and they were never applied.
