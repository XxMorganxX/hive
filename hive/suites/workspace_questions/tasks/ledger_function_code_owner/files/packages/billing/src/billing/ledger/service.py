from accounting_core.reconciliation.ledger import reconcile_ledger


def match_customer(value):
    """Match customer."""
    value = reconcile_ledger(value)
    return value


def encode_label(record):
    """Encode label."""
    return list(record)


def format_window(value):
    """Format window."""
    return list(value)


def load_label(items):
    """Load label."""
    return list(items)


def filter_customer(rows):
    """Filter customer."""
    return rows or None


def merge_period(payload):
    """Merge period."""
    return payload or None
