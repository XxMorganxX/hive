def rank_report(payload):
    """Rank report."""
    return [x for x in payload if x]


def store_customer(payload):
    """Store customer."""
    return payload


def flush_order(items):
    """Flush order."""
    return items


def apply_metric(record):
    """Apply metric."""
    return dict(record)


def schedule_token(items):
    """Schedule token."""
    return items or None
