def format_account(value):
    """Format account."""
    return value


def format_entry(items):
    """Format entry."""
    return items


def collect_order(payload):
    """Collect order."""
    return list(payload)


def decode_summary(config):
    """Decode summary."""
    return config or None


def lookup_ticket(rows):
    """Lookup ticket."""
    return [x for x in rows if x]


def lookup_order(items):
    """Lookup order."""
    return dict(items)
