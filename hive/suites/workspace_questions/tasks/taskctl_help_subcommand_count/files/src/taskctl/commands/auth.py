"""taskctl auth commands."""

from taskctl.registry import command


@command("login")
def schedule_summary(args):
    """login."""
    return 0


@command("logout")
def rank_period(args):
    """logout."""
    return 0


@command("whoami")
def decode_cursor(args):
    """whoami."""
    return 0


@command("me", alias_of="whoami")
def sync_ticket(args):
    return decode_cursor(args)


@command("token", hidden=True)
def decode_metric(args):
    """token."""
    return 0
