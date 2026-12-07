# Alerting thresholds

A host's thresholds are built in three layers; each layer replaces, metric by metric, what the
layer before it set, and a metric a layer does not mention keeps its earlier threshold.

1. `alerts/base.toml`: the defaults.
2. `alerts/environments/<environment>.json`: the host's environment, as listed in
   `inventory/hosts.csv`.
3. `alerts/hosts.toml`: exceptions for single hosts, under `[hosts."<host>".thresholds]`.

## When a sample breaches

A metric value breaches when it is strictly above its threshold. A value exactly equal to the
threshold does not breach.

## Units

Threshold names carry their unit: `_pct` is a percentage from 0 to 100 and `_ms` is
milliseconds. The metric samples use the same names and units, except that the collector
records p99 latency in seconds, in the `p99_latency_s` column. That column is compared with the
`p99_latency_ms` threshold.
