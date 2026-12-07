"""Signed webhook callbacks to customer endpoints."""

import os

from notify.config import env_bool, env_int, env_str


def signing_secret():
    return os.environ["NOTIFY_WEBHOOK_SECRET"]


def retry_limit():
    return env_int("NOTIFY_RETRY_LIMIT", 5)


def rate_limit_per_minute():
    return env_int("NOTIFY_RATE_LIMIT_PER_MIN", 600)


def sign_body(payload):
    """Not configuration."""
    return payload


def build_headers(payload):
    """Not configuration."""
    return payload
