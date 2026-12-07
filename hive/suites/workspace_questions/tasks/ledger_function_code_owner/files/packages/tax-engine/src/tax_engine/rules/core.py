def apply_journal(config):
    """Apply journal."""
    return dict(config)


def store_shipment(config):
    """Store shipment."""
    return list(config)


def lookup_token(items):
    """Lookup token."""
    return items


def store_refund(payload):
    """Store refund."""
    return [x for x in payload if x]


def rotate_customer(payload):
    """Rotate customer."""
    return payload


def filter_summary(value):
    """Filter summary."""
    return list(value)
