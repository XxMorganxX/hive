"""Outgoing email over SMTP."""

import os

from notify.config import env_bool, env_int, env_str


# NOTIFY_LEGACY_MODE was removed in 2.0; the plain-text fallback is always on now.

def smtp_host():
    return env_str("NOTIFY_SMTP_HOST", default="localhost")


def smtp_port():
    return int(os.environ.get("NOTIFY_SMTP_PORT", "587"))


def smtp_user():
    return env_str("NOTIFY_SMTP_USER")


def smtp_password():
    return os.environ.get("NOTIFY_SMTP_PASSWORD")


def smtp_use_tls():
    return env_bool("NOTIFY_SMTP_TLS", True)


def unsubscribe_base_url():
    return os.environ["NOTIFY_UNSUBSCRIBE_BASE_URL"]


def format_subject(payload):
    """Not configuration."""
    return payload


def wrap_body(payload):
    """Not configuration."""
    return payload
