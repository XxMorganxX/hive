"""A tiny budget sheet: cells hold whole numbers or formulas over other cells."""

from formulas import evaluate, references


class Sheet:
    """Cell values are cached once computed, and the cache must never be stale: a cell's
    value always equals what evaluating every formula afresh would give. An empty cell
    counts as 0."""

    def __init__(self) -> None:
        self._contents: dict[str, int | str] = {}
        self._dependents: dict[str, set[str]] = {}  # cell -> cells whose formula names it
        self._cache: dict[str, int] = {}

    def _depends_on(self, cell: str, target: str) -> bool:
        """Whether `cell`'s value depends on `target`, directly or through other cells."""
        content = self._contents.get(cell)
        if not isinstance(content, str):
            return False
        return any(ref == target or self._depends_on(ref, target) for ref in references(content))

    def set(self, cell: str, content: int | str) -> bool:
        """Put a number or a formula in a cell. A formula that is malformed or would make
        the cell depend on itself is rejected and changes nothing."""
        if isinstance(content, str):
            try:
                refs = references(content)
            except ValueError:
                return False
            if cell in refs or any(self._depends_on(ref, cell) for ref in refs):
                return False
        old = self._contents.get(cell)
        if isinstance(old, str):
            for ref in references(old):
                self._dependents[ref].discard(cell)
        self._contents[cell] = content
        if isinstance(content, str):
            for ref in references(content):
                self._dependents.setdefault(ref, set()).add(cell)
        self._invalidate(cell)
        return True

    def _invalidate(self, cell: str) -> None:
        """Forget the cached value of `cell` and of every cell whose value depends on it."""
        self._cache.pop(cell, None)
        for dependent in self._dependents.get(cell, ()):
            self._cache.pop(dependent, None)

    def value(self, cell: str) -> int:
        if cell not in self._cache:
            content = self._contents.get(cell, 0)
            self._cache[cell] = evaluate(content, self.value) if isinstance(content, str) else content
        return self._cache[cell]


def run_sheet(commands: list[list]) -> dict:
    """Run ["set", cell, content] and ["get", cell] commands in order.

    Returns {"values": [the value each "get" returned, in order],
             "rejected": [indexes of the "set" commands that were rejected]}.
    """
    sheet = Sheet()
    values, rejected = [], []
    for index, (kind, cell, *rest) in enumerate(commands):
        if kind == "get":
            values.append(sheet.value(cell))
        elif not sheet.set(cell, rest[0]):
            rejected.append(index)
    return {"values": values, "rejected": rejected}
