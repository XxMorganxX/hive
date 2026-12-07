"""Reference answer for pinned_library_breaking_changes: run with the task's files/ tree as the working directory.

The installed geokit version is the exact pin in constraints.txt (requirements.in only gives a
lower bound). Count the bullets under "Breaking changes" in every released version newer than
the pin, comparing versions numerically and skipping the Unreleased section.
"""

import re
from pathlib import Path

PIN = re.compile(r"^geokit==([0-9.]+)\s*$", re.MULTILINE)
VERSION = re.compile(r"^## \[(.+?)\]")


def as_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


(pinned,) = PIN.findall(Path("constraints.txt").read_text(encoding="utf-8"))
counts: dict[str, int] = {}
version = subsection = None
for line in Path("docs/third_party/geokit/CHANGELOG.md").read_text(encoding="utf-8").splitlines():
    if match := VERSION.match(line):
        version, subsection = match.group(1), None
        counts[version] = 0
    elif line.startswith("### "):
        subsection = line[4:].strip()
    elif line.startswith("- ") and subsection == "Breaking changes":
        counts[version] += 1

print(sum(count for version, count in counts.items() if version != "Unreleased" and as_tuple(version) > as_tuple(pinned)))
