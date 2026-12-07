"""Reference answer for reportgen_startup_module_count: run with the task's files/ tree as the working directory.

Follows the rules in docs/startup.md statically: load the entry module named in pyproject.toml,
run its module-level imports (not those inside functions or under `if TYPE_CHECKING:`), load
parent packages' __init__.py files along the way, and count the loaded reportgen modules that
are not __init__.py files.
"""

import ast
import tomllib
from pathlib import Path

SOURCE_ROOT = Path("src")
TOP_PACKAGE = "reportgen"
SCRIPT = "reportgen"


def file_for(module: str) -> Path | None:
    base = SOURCE_ROOT.joinpath(*module.split("."))
    if (base / "__init__.py").exists():
        return base / "__init__.py"
    if base.with_suffix(".py").exists():
        return base.with_suffix(".py")
    return None


def module_level_imports(tree: ast.Module):
    """Import statements that run at load time: skip function bodies and `if TYPE_CHECKING:` bodies."""
    pending = list(tree.body)
    while pending:
        node = pending.pop(0)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        elif isinstance(node, ast.If):
            test = node.test
            is_type_checking = (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
                isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")
            if not is_type_checking:
                pending += node.body
            pending += node.orelse
        else:
            for field in ("body", "orelse", "finalbody", "handlers"):
                pending += [child for child in getattr(node, field, []) if isinstance(child, ast.AST)]


loaded: set[str] = set()


def load(module: str) -> None:
    parts = module.split(".")
    if parts[0] != TOP_PACKAGE:
        return
    for depth in range(1, len(parts) + 1):
        name = ".".join(parts[:depth])
        if name in loaded or file_for(name) is None:
            continue
        loaded.add(name)
        path = file_for(name)
        package = name if path.name == "__init__.py" else name.rsplit(".", 1)[0]
        for node in module_level_imports(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    load(alias.name)
                continue
            if node.level:
                anchor = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join(anchor + ([node.module] if node.module else []))
            else:
                base = node.module
            load(base)
            for alias in node.names:
                if file_for(f"{base}.{alias.name}") is not None:
                    load(f"{base}.{alias.name}")


entry = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"][SCRIPT].split(":")[0]
load(entry)
print(sum(1 for name in loaded if file_for(name).name != "__init__.py"))
