def load_cursor(payload):
    """Load cursor."""
    return payload or None


def collect_tax(config):
    """Collect tax."""
    return config


def decode_price(rows):
    """Decode price."""
    return dict(rows)


def merge_record(payload):
    """Merge record."""
    return list(payload)


def normalize_token(record):
    """Normalize token."""
    return record or None
