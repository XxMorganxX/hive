"""The latency summary posted after every load test."""

from stats import histogram, percentile

DEFAULT_PERCENTILES = (50, 90, 99)
DEFAULT_BUCKET_MS = 100
DECIMAL_PLACES = 2


def latency_report(samples_ms: list[float], percentiles: list[float] = DEFAULT_PERCENTILES,
                   bucket_ms: int = DEFAULT_BUCKET_MS) -> dict:
    """Summarize request latencies, in milliseconds.

    Returns {
        "count": number of samples,
        "mean": the mean latency,
        "percentiles": {"p50": ..., "p99.9": ...} for each requested percentile, keyed by "p"
                       and the percentile written without trailing zeros (see stats.percentile),
        "histogram": samples per bucket of `bucket_ms` milliseconds (see stats.histogram),
    }
    with the mean and the percentiles rounded to two decimal places. Raises ValueError if
    there are no samples, if a percentile is outside 0..100 or if `bucket_ms` is not positive.
    """
    if not samples_ms:
        raise ValueError("no latency samples")
    if bucket_ms <= 0:
        raise ValueError(f"bucket_ms must be positive, got {bucket_ms}")
    ordered = sorted(samples_ms)
    report_percentiles = {}
    for percent in percentiles:
        if not 0 <= percent <= 100:
            raise ValueError(f"percentile must be between 0 and 100, got {percent}")
        report_percentiles[f"p{percent:g}"] = round(percentile(ordered, percent), DECIMAL_PLACES)
    return {
        "count": len(ordered),
        "mean": round(sum(ordered) / len(ordered), DECIMAL_PLACES),
        "percentiles": report_percentiles,
        "histogram": histogram(ordered, bucket_ms),
    }
