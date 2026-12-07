"""Mobile push notifications (APNs and FCM)."""

import os

from notify.config import env_bool, env_int, env_str


def apns_key_id():
    return os.environ["NOTIFY_PUSH_APNS_KEY_ID"]


def apns_team_id():
    return env_str("NOTIFY_PUSH_APNS_TEAM")


def fcm_server_key():
    return os.environ.get("NOTIFY_PUSH_FCM_KEY")


def rate_limit_per_minute():
    return int(os.getenv("NOTIFY_RATE_LIMIT_PER_MIN", "600"))


def build_payload(payload):
    """Not configuration."""
    return payload


def truncate_alert(payload):
    """Not configuration."""
    return payload
