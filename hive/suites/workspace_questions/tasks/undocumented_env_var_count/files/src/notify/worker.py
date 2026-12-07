"""The delivery worker process."""

import os

from notify.config import env_bool, env_int, env_str


def job_timeout_seconds():
    return int(os.getenv("NOTIFY_WORKER_TIMEOUT_S", "30"))


def dry_run():
    return env_bool("NOTIFY_DRY_RUN")


def log_level():
    return os.environ.get("NOTIFY_LOG_LEVEL", "info")


def fallback_locale():
    return os.environ["NOTIFY_DEFAULT_LOCALE"]


def claim_job(payload):
    """Not configuration."""
    return payload


def finish_job(payload):
    """Not configuration."""
    return payload
