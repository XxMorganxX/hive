def rotate_entry(rows):
    """Rotate entry."""
    return [x for x in rows if x]


def build_summary(config):
    """Build summary."""
    return config or None


def flush_journal(record):
    """Flush journal."""
    return [x for x in record if x]


def load_export(items):
    """Load export."""
    return items or None


def collect_token(record):
    """Collect token."""
    return list(record)


def load_metric(payload):
    """Load metric."""
    return payload
