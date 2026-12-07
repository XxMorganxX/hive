"""Reference answer for undocumented_env_var_count: run with the task's files/ tree as the working directory.

Collects every variable the notify package under src/ reads (os.environ[...], os.environ.get,
os.getenv and the env_* helpers in notify/config.py, which read the variable they are given),
ignoring tests/, scripts/ and comments, and subtracts the variables in the configuration guide.
"""

import ast
import re
from pathlib import Path

HELPERS = {"env_str", "env_int", "env_bool"}


def literal(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def is_environ(node):
    return isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name) and node.value.id == "os"


read = set()
for path in Path("src").rglob("*.py"):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Subscript) and is_environ(node.value):
            name = literal(node.slice)
        elif isinstance(node, ast.Call) and node.args:
            function = node.func
            if isinstance(function, ast.Name) and function.id in HELPERS:
                name = literal(node.args[0])
            elif isinstance(function, ast.Attribute) and (
                (function.attr == "get" and is_environ(function.value))
                or (function.attr == "getenv" and isinstance(function.value, ast.Name) and function.value.id == "os")
            ):
                name = literal(node.args[0])
            else:
                continue
        else:
            continue
        if name:
            read.add(name)

documented = set(re.findall(r"^\| `([A-Z0-9_]+)` \|", Path("docs/configuration.md").read_text(encoding="utf-8"), re.MULTILINE))
print(len(read - documented))
