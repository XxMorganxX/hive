"""Parsing and evaluating the sheet's small formula language."""

import re
from collections.abc import Callable

# A formula is "=" then cell names and whole numbers joined by + and -, e.g. "=A1+B2-40".
TOKEN = re.compile(r"\s*(?:([A-Z]+[0-9]+)|([0-9]+)|([+-]))")


def tokens(formula: str) -> list[str]:
    """The tokens after the leading "="; raises ValueError on anything else."""
    if not formula.startswith("="):
        raise ValueError(f"bad formula {formula!r}")
    body = formula[1:]
    position, found = 0, []
    while position < len(body.rstrip()):
        match = TOKEN.match(body, position)
        if match is None:
            raise ValueError(f"bad formula {formula!r}")
        found.append(match.group(match.lastindex))
        position = match.end()
    if not found or len(found) % 2 == 0 or any((token in "+-") != (index % 2 == 1) for index, token in enumerate(found)):
        raise ValueError(f"bad formula {formula!r}")
    return found


def references(formula: str) -> set[str]:
    """The cell names a formula refers to."""
    return {token for token in tokens(formula) if token[0].isalpha()}


def evaluate(formula: str, value_of: Callable[[str], int]) -> int:
    """The formula's value, left to right, looking cells up with `value_of`."""
    parts = tokens(formula)
    total = _operand(parts[0], value_of)
    for operator, operand in zip(parts[1::2], parts[2::2]):
        total = total + _operand(operand, value_of) if operator == "+" else total - _operand(operand, value_of)
    return total


def _operand(token: str, value_of: Callable[[str], int]) -> int:
    return value_of(token) if token[0].isalpha() else int(token)
