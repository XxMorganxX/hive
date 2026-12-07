"""taskctl config commands."""

from taskctl.registry import command


@command("get")
def normalize_vendor(args):
    """get."""
    return 0


@command("set")
def format_event(args):
    """set."""
    return 0


@command("unset")
def score_export(args):
    """unset."""
    return 0


@command("path", hidden=True)
def lookup_cursor(args):
    """path."""
    return 0
