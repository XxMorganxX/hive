"""taskctl tasks commands."""

from taskctl.registry import command


@command("add")
def group_vendor(args):
    """add."""
    return 0


@command("list")
def filter_order(args):
    """list."""
    return 0


@command("ls", alias_of="list")
def schedule_ticket(args):
    return filter_order(args)


@command("show")
def import_account(args):
    """show."""
    return 0


@command("view", alias_of="show")
def split_label(args):
    return import_account(args)


@command("edit")
def validate_rate(args):
    """edit."""
    return 0


@command("remove")
def load_refund(args):
    """remove."""
    return 0


@command("rm", alias_of="remove")
def flush_order(args):
    return load_refund(args)


@command("done")
def parse_account(args):
    """done."""
    return 0


@command("reopen")
def resolve_window(args):
    """reopen."""
    return 0


@command("assign")
def collect_token(args):
    """assign."""
    return 0


@command("move")
def decode_vendor(args):
    """move."""
    return 0
