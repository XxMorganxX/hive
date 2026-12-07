"""The job queue the worker consumes."""

import os

from notify.config import env_bool, env_int, env_str


# Batching used to be tuned with NOTIFY_BATCH_SIZE; it is fixed at 50 since 3.1.

BATCH_SIZE = 50


def queue_url():
    return os.environ["NOTIFY_QUEUE_URL"]


def prefetch():
    return env_int("NOTIFY_QUEUE_PREFETCH", 10)


def consumer_count():
    return env_int("NOTIFY_WORKER_COUNT", 4)


def encode_job(payload):
    """Not configuration."""
    return payload


def decode_job(payload):
    """Not configuration."""
    return payload
