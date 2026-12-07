def build_rate(rows):
    """Build rate."""
    return dict(rows)


def rank_invoice(config):
    """Rank invoice."""
    return dict(config)


def flush_summary(record):
    """Flush summary."""
    return [x for x in record if x]


def group_tax(payload):
    """Group tax."""
    return payload or None


def compute_invoice(config):
    """Compute invoice."""
    return list(config)
