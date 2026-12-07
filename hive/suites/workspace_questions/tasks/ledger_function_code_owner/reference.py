"""Reference answer for ledger_function_code_owner: run with the task's files/ tree as the working directory.

Finds the file that defines reconcile_ledger, then applies CODEOWNERS with the rule its header
states: the last matching pattern wins.
"""

import fnmatch
import re
from pathlib import Path

DEFINITION = re.compile(r"^\s*def reconcile_ledger\(", re.MULTILINE)

defining = [path for path in Path(".").rglob("*.py") if DEFINITION.search(path.read_text(encoding="utf-8"))]
assert len(defining) == 1, defining
target = defining[0].as_posix()


def matches(pattern: str, path: str) -> bool:
    if "/" not in pattern.rstrip("/"):
        return fnmatch.fnmatch(path.rsplit("/", 1)[-1], pattern)
    pattern_parts = pattern.strip("/").split("/")
    path_parts = path.split("/")
    if len(path_parts) <= len(pattern_parts):
        return False
    return all(fnmatch.fnmatch(part, glob) for part, glob in zip(path_parts, pattern_parts))


owner = None
for line in Path("CODEOWNERS").read_text(encoding="utf-8").splitlines():
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    pattern, team = line.split()
    if matches(pattern, target):
        owner = team
print(owner)
