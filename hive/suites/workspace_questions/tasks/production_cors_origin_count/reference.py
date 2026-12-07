"""Reference answer for production_cors_origin_count: run with the task's files/ tree as the working directory.

Per docs/config-loading.md: merge config/base.json, config/production.json and
config/overrides/production.json in that order; objects merge, lists replace, and a `key+`
appends to the list built so far. The answer is the length of the effective
cors.allowed_origins list.
"""

import json
from pathlib import Path


def merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if key.endswith("+"):
            merged[key[:-1]] = list(merged.get(key[:-1], [])) + list(value)
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


config = {}
for path in ("config/base.json", "config/production.json", "config/overrides/production.json"):
    config = merge(config, json.loads(Path(path).read_text(encoding="utf-8")))
print(len(config["cors"]["allowed_origins"]))
