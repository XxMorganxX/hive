"""Reference answer for fleet_backup_failures: run with the task's files/ tree as the working directory.

For each production host in config/inventory.toml, parse its log format, convert end times to UTC,
and count failed runs whose end line falls in [2026-11-09T00:00Z, 2026-11-16T00:00Z).
"""

import re
import tomllib
from datetime import datetime, timezone
from pathlib import Path

WEEK_START = datetime(2026, 11, 9, tzinfo=timezone.utc)
WEEK_END = datetime(2026, 11, 16, tzinfo=timezone.utc)


def failed_end_times(host: str, text: str):
    for line in text.splitlines():
        if host.startswith("pg-"):
            if "event=end" in line and "status=failed" in line:
                yield datetime.fromisoformat(line.split()[0].replace("Z", "+00:00"))
        elif host == "files-eu":
            if "snapshot finished" in line and "status=error" in line:
                stamp = re.match(r"^(\S+ [+-]\d{4})", line).group(1)
                yield datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S %z")
        elif host == "files-us":
            if "phase=end" in line and "result=error" in line:
                yield datetime.fromtimestamp(int(line.split()[0]), tz=timezone.utc)
        else:
            raise ValueError(f"no parser for {host}")


inventory = tomllib.loads(Path("config/inventory.toml").read_text(encoding="utf-8"))["hosts"]
count = 0
for host, info in inventory.items():
    if info["env"] != "production":
        continue
    text = Path(info["log"]).read_text(encoding="utf-8")
    count += sum(1 for end in failed_end_times(host, text) if WEEK_START <= end < WEEK_END)
print(count)
