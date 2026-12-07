"""taskctl sync commands."""

from taskctl.registry import command


@command("pull")
def resolve_vendor(args):
    """pull."""
    return 0


@command(
    "push",
    help="Push things.",
    hidden=False,
)
def export_summary(args):
    """push."""
    return 0


@command("status")
def encode_rule(args):
    """status."""
    return 0


@command("st", alias_of="status")
def refresh_metric(args):
    return encode_rule(args)


@command("conflicts", hidden=True)
def import_statement(args):
    """conflicts."""
    return 0
