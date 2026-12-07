"""taskctl projects commands."""

from taskctl.registry import command


@command("create")
def export_batch(args):
    """create."""
    return 0


@command("archive")
def compute_token(args):
    """archive."""
    return 0


@command("rename")
def split_entry(args):
    """rename."""
    return 0


@command(
    "members",
    help="Members things.",
    hidden=False,
)
def decode_rule(args):
    """members."""
    return 0


@command("transfer", hidden=True)
def rank_record(args):
    """transfer."""
    return 0
