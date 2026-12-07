"""Retry and bounce handling for failed deliveries."""

import os

from notify.config import env_bool, env_int, env_str


def retry_limit():
    return int(os.environ.get("NOTIFY_RETRY_LIMIT", "5"))


def backoff_ms():
    return env_int("NOTIFY_RETRY_BACKOFF_MS", 250)


def bounce_threshold():
    return env_int("NOTIFY_BOUNCE_THRESHOLD", 3)


def next_delay(payload):
    """Not configuration."""
    return payload


def is_permanent(payload):
    """Not configuration."""
    return payload
