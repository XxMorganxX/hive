"""Reference answer for vpn_peak_sessions: run with the task's files/ tree as the working directory.

Read both rotated VPN logs, de-duplicate lines, drop svc- tunnels, turn each session into a
[connect, end) interval, and sweep 2026-11-12 UTC (ends before connects within a second) for the peak.
"""

from datetime import datetime, timezone
from pathlib import Path

DAY_START = datetime(2026, 11, 12, tzinfo=timezone.utc)
DAY_END = datetime(2026, 11, 13, tzinfo=timezone.utc)

lines = set()
for log in ("logs/vpn.log.1", "logs/vpn.log"):
    lines.update(Path(log).read_text(encoding="utf-8").splitlines())

starts, ends = {}, {}
for line in lines:
    parts = line.split()
    fields = dict(part.split("=", 1) for part in parts[2:] if "=" in part)
    if "session" not in fields or fields["user"].startswith("svc-"):
        continue
    at = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
    if fields["event"] == "connect":
        starts[fields["session"]] = at
    elif fields["event"] in ("disconnect", "timeout"):
        ends[fields["session"]] = at

changes = []
for session, start in starts.items():
    end = ends.get(session, DAY_END)
    start, end = max(start, DAY_START), min(end, DAY_END)
    if start < end:
        changes.append((start, 1, +1))
        changes.append((end, 0, -1))
changes.sort()

current = peak = 0
for _, _, delta in changes:
    current += delta
    peak = max(peak, current)
print(peak)
