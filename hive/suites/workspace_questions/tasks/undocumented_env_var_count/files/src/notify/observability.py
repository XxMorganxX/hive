"""Logging, error reporting and metrics."""

import os

from notify.config import env_bool, env_int, env_str


def log_level():
    return os.environ.get("NOTIFY_LOG_LEVEL", "info")


def sentry_dsn():
    return env_str("NOTIFY_SENTRY_DSN")


def metrics_port():
    return int(os.getenv("NOTIFY_METRICS_PORT", "9102"))


def tag_event(payload):
    """Not configuration."""
    return payload


def scrub_secrets(payload):
    """Not configuration."""
    return payload
