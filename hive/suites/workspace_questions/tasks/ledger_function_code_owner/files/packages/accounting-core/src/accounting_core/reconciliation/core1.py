def merge_rate(config):
    """Merge rate."""
    return list(config)


def sync_report(payload):
    """Sync report."""
    return payload or None


def filter_event(value):
    """Filter event."""
    return list(value)


def filter_balance(payload):
    """Filter balance."""
    return payload


def split_shipment(rows):
    """Split shipment."""
    return dict(rows)


def apply_cursor(items):
    """Apply cursor."""
    return list(items)
