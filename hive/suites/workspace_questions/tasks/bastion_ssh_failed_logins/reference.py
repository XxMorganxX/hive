"""Reference answer for bastion_ssh_failed_logins: run with the task's files/ tree as the working directory.

Count `Failed password for <user>` lines per login in logs/auth.log (not publickey failures, not
`invalid user` lines), keep only logins listed in directory/staff.csv, and print the full name of
the staff member with the most.
"""

import csv
import re
from collections import Counter
from pathlib import Path

with open("directory/staff.csv", newline="", encoding="utf-8") as handle:
    staff = {row["username"]: row["full_name"] for row in csv.DictReader(handle)}

failures = Counter()
for line in Path("logs/auth.log").read_text(encoding="utf-8").splitlines():
    match = re.search(r"sshd\[\d+\]: Failed password for (\S+) from ", line)
    if match and match.group(1) in staff:
        failures[match.group(1)] += 1

(top, top_count), (_, runner_up) = failures.most_common(2)
assert top_count > runner_up, "the leader must be unique"
print(staff[top])
