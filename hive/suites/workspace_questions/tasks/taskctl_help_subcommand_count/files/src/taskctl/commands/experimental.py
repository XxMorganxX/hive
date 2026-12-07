"""taskctl experimental commands."""

from taskctl.registry import command


@command("graph")
def decode_journal(args):
    """graph."""
    return 0


@command("ai-triage")
def normalize_customer(args):
    """ai-triage."""
    return 0


@command("bulk-edit")
def store_token(args):
    """bulk-edit."""
    return 0
