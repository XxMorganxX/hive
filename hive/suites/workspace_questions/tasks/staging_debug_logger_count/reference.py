"""Reference answer for staging_debug_logger_count: run with the task's files/ tree as the working directory.

Per docs/logging.md: merge logging/staging.json into logging/base.json (objects key by key,
null deletes). For each logger named in base.json, its effective level is its merged level, or
the merged root level if it has none or was removed. Count the loggers at DEBUG.
"""

import json
from pathlib import Path


def merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if value is None:
            merged.pop(key, None)
        elif isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


base = json.loads(Path("logging/base.json").read_text(encoding="utf-8"))
merged = merge(base, json.loads(Path("logging/staging.json").read_text(encoding="utf-8")))
root = merged["root"]["level"]
print(sum(merged["loggers"].get(name, {}).get("level", root) == "DEBUG" for name in base["loggers"]))
