"""Reference answer for release_download_clients: run with the task's files/ tree as the working directory.

Collect client IPs of 200 GET requests for /downloads/ files containing 1.4.2 from both edge logs
(combined log format on edge-a, JSON lines on edge-b), drop the uptime monitor's IPs from
config/monitoring.ini, and count the distinct addresses.
"""

import configparser
import json
import re
from pathlib import Path

monitoring = configparser.ConfigParser()
monitoring.read("config/monitoring.ini", encoding="utf-8")
monitors = {ip.strip() for ip in monitoring["uptime"]["probe_ips"].split(",")}


def is_download(method: str, path: str, status: int) -> bool:
    return method == "GET" and status == 200 and path.startswith("/downloads/") and "1.4.2" in path.rsplit("/", 1)[-1]


clients = set()
combined = re.compile(r'^(\S+) \S+ \S+ \[[^\]]+\] "(\S+) (\S+) [^"]*" (\d{3}) ')
for log in Path("logs/edge-a").iterdir():
    for line in log.read_text(encoding="utf-8").splitlines():
        ip, method, path, status = combined.match(line).groups()
        if is_download(method, path, int(status)):
            clients.add(ip)
for log in Path("logs/edge-b").iterdir():
    for line in log.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if is_download(record["method"], record["uri"], record["status"]):
            clients.add(record["client"])
print(len(clients - monitors))
