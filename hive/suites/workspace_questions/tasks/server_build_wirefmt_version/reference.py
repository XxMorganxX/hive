"""Reference answer for server_build_wirefmt_version: run with the task's files/ tree as the working directory.

Collects the wirefmt constraints of the server build's members (workspace.toml), then picks the
highest release in index/wirefmt.json that is neither yanked nor a pre-release and satisfies all
of them, with the comparison and ~= rules from docs/dependency-resolution.md.
"""

import json
import re
import tomllib
from pathlib import Path

DEPENDENCY = "wirefmt"
BUILD = "server"
RELEASE = re.compile(r"^\d+(\.\d+)*$")


def parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def compare(left: str, right: str) -> int:
    a, b = parts(left), parts(right)
    width = max(len(a), len(b))
    a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def satisfies(version: str, clause: str) -> bool:
    operator, bound = re.fullmatch(r"(~=|==|!=|>=|<=|>|<)\s*([\d.]+)", clause.strip()).groups()
    order = compare(version, bound)
    if operator == "~=":
        prefix = parts(bound)[:-1]
        upper = ".".join(map(str, prefix[:-1] + (prefix[-1] + 1,)))
        return order >= 0 and compare(version, upper) < 0
    return {"==": order == 0, "!=": order != 0, ">=": order >= 0, "<=": order <= 0, ">": order > 0, "<": order < 0}[operator]


workspace = tomllib.loads(Path("workspace.toml").read_text(encoding="utf-8"))
clauses = []
for member in workspace["builds"][BUILD]["members"]:
    project = tomllib.loads(Path(f"packages/{member}/pyproject.toml").read_text(encoding="utf-8"))["project"]
    for requirement in project.get("dependencies", []):
        match = re.fullmatch(rf"{DEPENDENCY}\s*(.*)", requirement.strip())
        if match and match.group(1):
            clauses += match.group(1).split(",")

releases = json.loads(Path(f"index/{DEPENDENCY}.json").read_text(encoding="utf-8"))["releases"]
eligible = [
    release["version"]
    for release in releases
    if not release["yanked"] and RELEASE.match(release["version"]) and all(satisfies(release["version"], c) for c in clauses)
]
best = eligible[0]
for version in eligible[1:]:
    if compare(version, best) > 0:
        best = version
print(best)
