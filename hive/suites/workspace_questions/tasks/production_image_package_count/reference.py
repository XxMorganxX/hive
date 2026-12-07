"""Reference answer for production_image_package_count: run with the task's files/ tree as the working directory.

Per deploy/README.md: start from the project's dependencies plus the extras in deploy/image.toml
(never [dependency-groups]), evaluate every marker for sys_platform == "linux", follow uv.lock
transitively, and count distinct packages other than the project itself.
"""

import re
import tomllib
from pathlib import Path

PLATFORM = "linux"
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9_.-]+)[^;]*(?:;\s*(.+))?$")


def marker_holds(marker):
    if not marker:
        return True
    match = re.fullmatch(r"sys_platform\s*(==|!=)\s*['\"](\w+)['\"]", marker.strip())
    operator, value = match.groups()
    return (PLATFORM == value) == (operator == "==")


project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
extras = tomllib.loads(Path("deploy/image.toml").read_text(encoding="utf-8"))["image"]["extras"]
requirements = list(project["dependencies"])
for extra in extras:
    requirements += project["optional-dependencies"][extra]

lock = {package["name"]: package for package in tomllib.loads(Path("uv.lock").read_text(encoding="utf-8"))["package"]}
pending = []
for requirement in requirements:
    name, marker = REQUIREMENT.match(requirement).groups()
    if marker_holds(marker):
        pending.append(name)

installed = set()
while pending:
    name = pending.pop()
    if name in installed:
        continue
    installed.add(name)
    for dependency in lock[name].get("dependencies", []):
        if marker_holds(dependency.get("marker")):
            pending.append(dependency["name"])
installed.discard(project["name"])
print(len(installed))
