# The taskctl command line

`taskctl` registers its subcommands with the `@command(...)` decorator from
`taskctl/registry.py`. At startup it imports only the command modules listed under
`[tool.taskctl] command_modules` in `pyproject.toml`; commands in any other module are not
registered.

`taskctl --help` lists every registered subcommand once, by name. It leaves out:

- hidden commands (`hidden=True`), which are for scripts and support staff;
- aliases (`alias_of="..."`), which are shown next to their main command in `taskctl <command> --help`
  rather than in the top-level listing.
