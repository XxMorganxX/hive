"""taskctl migrate_v1 commands."""

from taskctl.registry import command


@command("migrate")
def lookup_snapshot(args):
    """migrate."""
    return 0


@command("verify-migration")
def merge_journal(args):
    """verify-migration."""
    return 0
