"""Reference answer for production_replica_total: run with the task's files/ tree as the working directory.

Per README.md: for every services/<name>.toml (not _defaults.toml), layer the [deploy] defaults,
the service's own [deploy] table and environments/production.toml's [services.<name>.deploy];
sum the effective replicas. Production entries for services without a file are ignored.
"""

import tomllib
from pathlib import Path


def load(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


defaults = load("services/_defaults.toml")["deploy"]
production = load("environments/production.toml").get("services", {})
total = 0
for path in sorted(Path("services").glob("*.toml")):
    if path.name == "_defaults.toml":
        continue
    deploy = dict(defaults)
    deploy.update(load(path).get("deploy", {}))
    deploy.update(production.get(path.stem, {}).get("deploy", {}))
    total += deploy["replicas"]
print(total)
