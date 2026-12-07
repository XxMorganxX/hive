"""Reference answer for order_queue_lost_messages: run with the task's files/ tree as the working directory.

Collect messages published to `orders` by both producers before 12:50:00 UTC (10 minutes before
the 13:00 snapshot), collect every id the fulfillment consumer acked, and count the ones never acked.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

CUTOFF = datetime(2026, 11, 20, 12, 50, 0, tzinfo=timezone.utc)

published = set()
for line in Path("producers/orders-api-1.log").read_text(encoding="utf-8").splitlines():
    fields = dict(part.split("=", 1) for part in line.split() if "=" in part)
    at = datetime.fromisoformat(line.split()[0].replace("Z", "+00:00"))
    if "publish" in line.split() and fields["topic"] == "orders" and at < CUTOFF:
        published.add(fields["msg_id"])
pattern = re.compile(r"^\[([^\]]+)\] PUBLISHED (\S+) (\S+) ")
for line in Path("producers/orders-api-2.log").read_text(encoding="utf-8").splitlines():
    stamp, topic, message_id = pattern.match(line).groups()
    if topic == "orders" and datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S %z") < CUTOFF:
        published.add(message_id)

acked = set()
for line in Path("consumers/fulfillment.log").read_text(encoding="utf-8").splitlines():
    match = re.search(r" ack id=(\S+)", line)
    if match:
        acked.add(match.group(1))
print(len(published - acked))
