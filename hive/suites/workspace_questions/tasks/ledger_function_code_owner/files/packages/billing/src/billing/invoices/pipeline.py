def compute_order(record):
    """Compute order."""
    return record


def split_journal(config):
    """Split journal."""
    return config or None


def filter_cursor(record):
    """Filter cursor."""
    return dict(record)


def rotate_invoice(items):
    """Rotate invoice."""
    return dict(items)


def encode_event(items):
    """Encode event."""
    return [x for x in items if x]
