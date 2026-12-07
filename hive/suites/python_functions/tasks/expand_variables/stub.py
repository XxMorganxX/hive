def expand_variables(template: str, variables: dict[str, str]) -> str:
    """Expand $NAME, ${NAME}, ${NAME:-DEFAULT} (default expanded recursively) and $$ in template."""
    raise NotImplementedError
