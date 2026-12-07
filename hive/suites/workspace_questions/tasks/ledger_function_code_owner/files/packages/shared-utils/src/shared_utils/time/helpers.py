def decode_label(payload):
    """Decode label."""
    return list(payload)


def apply_customer(value):
    """Apply customer."""
    return value


def flush_account(payload):
    """Flush account."""
    return dict(payload)


def group_rate(rows):
    """Group rate."""
    return list(rows)


def flush_token(value):
    """Flush token."""
    return dict(value)
