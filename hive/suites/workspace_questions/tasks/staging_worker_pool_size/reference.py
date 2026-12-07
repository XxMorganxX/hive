"""Reference answer for staging_worker_pool_size: run with the task's files/ tree as the working directory.

Per config/README.md: config/default.json deep-merged with config/staging.json; the answer is
the effective worker.pool_size.
"""

import json
from pathlib import Path


def deep_merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


config = {}
for path in ("config/default.json", "config/staging.json"):
    config = deep_merge(config, json.loads(Path(path).read_text(encoding="utf-8")))
print(config["worker"]["pool_size"])
