"""The command registry behind `taskctl`.

A module's commands are registered when the module is imported. main.py imports exactly the
modules named in [tool.taskctl] command_modules in pyproject.toml.
"""

COMMANDS = {}


def command(name, *, help="", hidden=False, alias_of=None):
    def register(function):
        COMMANDS[name] = {"function": function, "help": help, "hidden": hidden, "alias_of": alias_of}
        return function
    return register


def help_listing():
    """The commands `taskctl --help` prints: hidden commands and aliases are left out."""
    return sorted(name for name, spec in COMMANDS.items() if not spec["hidden"] and spec["alias_of"] is None)
