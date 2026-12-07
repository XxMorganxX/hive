"""Reference answer for staging_session_timeout_seconds: run with the task's files/ tree as the working directory.

Per settings/README.md: settings/base.toml, then settings/<ATLAS_ENV>.toml replaces keys table
by table, where the staging deployment's ATLAS_ENV comes from deploy/environments.csv (it is
not "staging"). The answer is the effective [session] timeout_minutes converted to seconds.
"""

import csv
import tomllib
from pathlib import Path

with open("deploy/environments.csv", newline="", encoding="utf-8") as handle:
    atlas_env = next(row["ATLAS_ENV"] for row in csv.DictReader(handle) if row["environment"] == "staging")

session = {}
for path in ("settings/base.toml", f"settings/{atlas_env}.toml"):
    session.update(tomllib.loads(Path(path).read_text(encoding="utf-8")).get("session", {}))
print(session["timeout_minutes"] * 60)
