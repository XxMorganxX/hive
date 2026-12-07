"""Reference answer for search_slow_requests: run with the task's files/ tree as the working directory.

Read the search endpoint's path prefix and slow_ms from config/latency.toml, then count access-log
lines whose path starts with that prefix and whose dur_ms is at or above slow_ms.
"""

import tomllib
from pathlib import Path

config = tomllib.loads(Path("config/latency.toml").read_text(encoding="utf-8"))
search = config["endpoints"]["search"]
prefix, threshold = search["path_prefix"], search.get("slow_ms", config["defaults"]["slow_ms"])

count = 0
for line in Path("logs/access.log").read_text(encoding="utf-8").splitlines():
    fields = dict(part.split("=", 1) for part in line.split()[1:])
    if fields["path"].startswith(prefix) and int(fields["dur_ms"]) >= threshold:
        count += 1
print(count)
