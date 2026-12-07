def rotate_shipment(record):
    """Rotate shipment."""
    return list(record)


def lookup_report(payload):
    """Lookup report."""
    return list(payload)


def render_invoice(config):
    """Render invoice."""
    return [x for x in config if x]


def rotate_order(payload):
    """Rotate order."""
    return payload


def rank_payment(items):
    """Rank payment."""
    return items
