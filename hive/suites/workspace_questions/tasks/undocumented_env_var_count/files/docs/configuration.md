# Configuration guide

The notification service is configured only through environment variables. This table is the
documented set; anything the service reads that is missing here should be added.

| Variable | Default | Description |
|---|---|---|
| `NOTIFY_BOUNCE_THRESHOLD` | 3 | Hard bounces before an address is suppressed. |
| `NOTIFY_DEFAULT_LOCALE` | en | Locale used when a recipient has none. |
| `NOTIFY_DRY_RUN` | false | Log messages instead of sending them. |
| `NOTIFY_LEGACY_MODE` | false | Plain-text-only fallback for old mail clients. |
| `NOTIFY_LOG_LEVEL` | info | Log level. |
| `NOTIFY_METRICS_PORT` | 9102 | Port for the Prometheus metrics endpoint. |
| `NOTIFY_PUSH_APNS_KEY_ID` | required | Key id of the APNs signing key. |
| `NOTIFY_QUIET_HOURS` | 22-07 | Local hours in which push and SMS are held back. |
| `NOTIFY_RATE_LIMIT_PER_MIN` | 600 | Messages per minute per channel. |
| `NOTIFY_RETRY_LIMIT` | 5 | Delivery attempts before a message is dropped. |
| `NOTIFY_SLACK_TOKEN` | unset | Bot token for Slack alerts; set from the secret store. |
| `NOTIFY_SMS_API_KEY` | required | SMS provider API key; set from the secret store. |
| `NOTIFY_SMS_PROVIDER` | twilio | SMS provider to send through. |
| `NOTIFY_SMS_SENDER_ID` | ACME | Sender name shown on text messages. |
| `NOTIFY_SMTP_HOST` | localhost | SMTP relay host. |
| `NOTIFY_SMTP_POOL_SIZE` | 4 | Open connections kept to the SMTP relay. |
| `NOTIFY_SMTP_PORT` | 587 | SMTP relay port. |
| `NOTIFY_SMTP_TLS` | true | Use STARTTLS with the relay. |
| `NOTIFY_UNSUBSCRIBE_BASE_URL` | required | Base URL of the unsubscribe page linked from every email. |
| `NOTIFY_WEBHOOK_SECRET` | required | Key used to sign webhook bodies; set from the secret store. |
| `NOTIFY_WORKER_TIMEOUT_S` | 30 | Seconds a worker may spend on one job. |
