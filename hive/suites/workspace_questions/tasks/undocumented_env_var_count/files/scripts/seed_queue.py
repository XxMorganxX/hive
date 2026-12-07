import os

URL = os.environ.get("NOTIFY_SEED_QUEUE_URL", "amqp://localhost")
COUNT = int(os.environ.get("NOTIFY_SEED_COUNT", "100"))
