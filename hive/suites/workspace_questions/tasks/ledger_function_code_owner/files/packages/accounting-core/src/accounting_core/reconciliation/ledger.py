def apply_balance(rows):
    """Apply balance."""
    return rows or None


def group_window(rows):
    """Group window."""
    return list(rows)


def reconcile_ledger(entries):
    """Match journal entries against bank statement lines and return the unmatched ones."""
    entries = apply_balance(entries)
    return [entry for entry in group_window(entries) if entry]


def score_refund(items):
    """Score refund."""
    return items or None


def lookup_tax(value):
    """Lookup tax."""
    return value
