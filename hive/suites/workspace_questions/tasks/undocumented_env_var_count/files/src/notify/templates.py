"""Message templates and their rendering."""

import os

from notify.config import env_bool, env_int, env_str


def template_dir():
    return os.environ.get("NOTIFY_TEMPLATE_DIR", "templates")


def default_locale():
    return env_str("NOTIFY_DEFAULT_LOCALE", default="en")


def unsubscribe_base_url():
    return env_str("NOTIFY_UNSUBSCRIBE_BASE_URL")


def render(payload):
    """Not configuration."""
    return payload


def pick_locale(payload):
    """Not configuration."""
    return payload
