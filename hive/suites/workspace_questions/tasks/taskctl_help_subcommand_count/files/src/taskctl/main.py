import importlib
import sys
import tomllib
from pathlib import Path

from taskctl.registry import COMMANDS, help_listing


def load_commands():
    config = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
    for module in config["tool"]["taskctl"]["command_modules"]:
        importlib.import_module(module)


def app():
    load_commands()
    if sys.argv[1:] in ([], ["--help"]):
        print("\n".join(help_listing()))
        return 0
    return COMMANDS[sys.argv[1]]["function"](sys.argv[2:])
