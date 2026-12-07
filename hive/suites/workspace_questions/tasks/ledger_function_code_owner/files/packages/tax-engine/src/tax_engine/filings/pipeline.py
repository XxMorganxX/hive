def match_payment(rows):
    """Match payment."""
    return dict(rows)


def build_invoice(rows):
    """Build invoice."""
    return rows or None


def sync_record(payload):
    """Sync record."""
    return list(payload)


def collect_export(payload):
    """Collect export."""
    return list(payload)


def schedule_rate(value):
    """Schedule rate."""
    return [x for x in value if x]


def validate_cursor(rows):
    """Validate cursor."""
    return [x for x in rows if x]
