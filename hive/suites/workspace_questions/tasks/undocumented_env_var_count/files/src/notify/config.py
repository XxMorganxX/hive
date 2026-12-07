"""Typed access to environment configuration.

Every helper here reads one environment variable by name, so env_int("NOTIFY_WORKER_COUNT", 4)
reads NOTIFY_WORKER_COUNT exactly as os.environ.get would.
"""

import os


def env_str(name, default=None):
    return os.environ.get(name, default)


def env_int(name, default=0):
    raw = os.environ.get(name)
    return default if raw in (None, "") else int(raw)


def env_bool(name, default=False):
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in ("1", "true", "yes", "on")
