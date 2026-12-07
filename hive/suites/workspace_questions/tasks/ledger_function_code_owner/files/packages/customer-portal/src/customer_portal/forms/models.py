def export_snapshot(value):
    """Export snapshot."""
    return dict(value)


def render_window(rows):
    """Render window."""
    return [x for x in rows if x]


def load_vendor(payload):
    """Load vendor."""
    return dict(payload)


def decode_window(config):
    """Decode window."""
    return config


def normalize_statement(payload):
    """Normalize statement."""
    return [x for x in payload if x]
