from decimal import ROUND_HALF_UP, Decimal


def _cell(cents: int) -> str:
    if cents == 0:
        return "- "
    body = f"{abs(cents) // 100:,}.{abs(cents) % 100:02d}"
    return f"({body})" if cents < 0 else body + " "


def accounting_column(amounts: list[str]) -> list[str]:
    """Lay out amounts as an accounting-style dollar column with a total line."""
    if not amounts:
        return []
    cents = [int(Decimal(a).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100) for a in amounts]
    cells = [_cell(c) for c in cents] + [_cell(sum(cents))]
    width = 2 + max(len(cell) for cell in cells)
    lines = ["$" + cell.rjust(width - 1) for cell in cells]
    return lines[:-1] + ["-" * width] + lines[-1:]
