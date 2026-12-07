"""Reference answer for orders_service_route_count: run with the task's files/ tree as the working directory.

services.toml maps the orders service to its package; every uncommented @router.<method>(...)
decorator in that package is one route.
"""

import re
import tomllib
from pathlib import Path

ROUTE = re.compile(r"^\s*@router\.(get|post|put|patch|delete|head|options)\(", re.MULTILINE)

package = tomllib.loads(Path("services.toml").read_text(encoding="utf-8"))["services"]["orders"]["package"]
print(sum(len(ROUTE.findall(path.read_text(encoding="utf-8"))) for path in Path(package).rglob("*.py")))
