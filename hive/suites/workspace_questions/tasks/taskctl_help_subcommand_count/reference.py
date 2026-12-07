"""Reference answer for taskctl_help_subcommand_count: run with the task's files/ tree as the working directory.

Imports the command modules named in pyproject.toml through the project's own registry and
counts what its help listing prints (hidden commands and aliases left out).
"""

import importlib
import sys
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True  # leave the fixture tree exactly as it was

sys.path.insert(0, str(Path("src").resolve()))
registry = importlib.import_module("taskctl.registry")
for module in tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["tool"]["taskctl"]["command_modules"]:
    importlib.import_module(module)
print(len(registry.help_listing()))
