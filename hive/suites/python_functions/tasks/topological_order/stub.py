def topological_order(tasks: list[str], dependencies: list[list[str]]) -> list[str] | None:
    """Return tasks in dependency order, always taking the smallest ready name next; None on a cycle."""
    raise NotImplementedError
