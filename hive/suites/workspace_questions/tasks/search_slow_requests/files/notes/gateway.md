# API gateway

The gateway writes one line per request to `logs/access.log` (5 November 2026, UTC). Fields are
`key=value` pairs after the timestamp. Latency thresholds for alerting are in `config/latency.toml`.
