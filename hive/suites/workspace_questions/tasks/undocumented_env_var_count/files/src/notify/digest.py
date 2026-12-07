"""Daily digest emails."""

import os

from notify.config import env_bool, env_int, env_str


def digest_hour():
    return env_int("NOTIFY_DIGEST_HOUR", 8)


def template_dir():
    return env_str("NOTIFY_TEMPLATE_DIR", default="templates")


def digest_locale():
    return env_str("NOTIFY_DEFAULT_LOCALE", default="en")


def quiet_hours():
    return os.getenv("NOTIFY_QUIET_HOURS", "22-07")


def group_by_user(payload):
    """Not configuration."""
    return payload


def summarize(payload):
    """Not configuration."""
    return payload
