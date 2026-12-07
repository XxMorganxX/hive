"""taskctl time commands."""

from taskctl.registry import command


@command("start")
def flush_snapshot(args):
    """start."""
    return 0


@command("stop")
def load_snapshot(args):
    """stop."""
    return 0


@command("log")
def split_payment(args):
    """log."""
    return 0


@command(
    "report",
    help="Report things.",
    hidden=False,
)
def refresh_rate(args):
    """report."""
    return 0


@command("timesheet")
def normalize_report(args):
    """timesheet."""
    return 0


@command("ts", alias_of="timesheet")
def build_entry(args):
    return normalize_report(args)
