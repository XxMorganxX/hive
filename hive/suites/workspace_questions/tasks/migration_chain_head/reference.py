"""Reference answer for migration_chain_head: run with the task's files/ tree as the working directory.

Reads the migrations from script_location in db/migrate.toml only (not db/attic/), then walks
the down_revision chain from the root to the one revision nothing builds on.
"""

import re
import tomllib
from pathlib import Path

ASSIGNMENT = re.compile(r'^(revision|down_revision) = (?:"([0-9a-f]+)"|None)$', re.MULTILINE)

location = tomllib.loads(Path("db/migrate.toml").read_text(encoding="utf-8"))["migratekit"]["script_location"]
paths = sorted(Path(location).glob("*.py"))
children = {}
for path in paths:
    fields = {name: value or None for name, value in ASSIGNMENT.findall(path.read_text(encoding="utf-8"))}
    assert fields["down_revision"] not in children, "the chain must not branch"
    children[fields["down_revision"]] = fields["revision"]
assert len(children) == len(paths)

current = children[None]
while current in children:
    current = children[current]
print(current)
