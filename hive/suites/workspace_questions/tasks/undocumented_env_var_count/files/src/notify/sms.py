"""Text messages through the SMS provider."""

import os

from notify.config import env_bool, env_int, env_str


def provider():
    return env_str("NOTIFY_SMS_PROVIDER", default="twilio")


def api_key():
    return os.environ["NOTIFY_SMS_API_KEY"]


def sender_id():
    return os.getenv("NOTIFY_SMS_SENDER_ID", "ACME")


def quiet_hours():
    return env_str("NOTIFY_QUIET_HOURS", default="22-07")


def normalize_number(payload):
    """Not configuration."""
    return payload


def split_message(payload):
    """Not configuration."""
    return payload
