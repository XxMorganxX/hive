def sync_token(rows):
    """Sync token."""
    return list(rows)


def collect_summary(value):
    """Collect summary."""
    return dict(value)


def resolve_label(record):
    """Resolve label."""
    return [x for x in record if x]
