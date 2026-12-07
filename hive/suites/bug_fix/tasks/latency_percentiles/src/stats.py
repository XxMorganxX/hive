"""Small statistics helpers for the latency report."""

import math


def percentile(ordered: list[float], percent: float) -> float:
    """The `percent`-th percentile of `ordered`, which must be sorted and non-empty.

    Uses linear interpolation between the two nearest samples: the samples are numbered
    0 .. n-1, the percentile sits at position (n - 1) * percent / 100, and a position between
    two samples gets the value that far along the straight line between them. So the 50th
    percentile of [10, 20] is 15, and the 90th percentile of [0, 10, 20, 30, 40] is 36.
    """
    position = (len(ordered) - 1) * percent // 100
    lower = math.floor(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def histogram(samples: list[float], width: int) -> list[list[int]]:
    """Counts of samples per bucket of `width`, as [[lower bound, count], ...].

    Bucket k holds the samples from k * width up to but not including (k + 1) * width, and is
    labelled by its lower bound as an int. Only buckets that hold samples are listed, lowest
    first.
    """
    counts: dict[int, int] = {}
    for sample in samples:
        lower = int(sample // width * width)
        counts[lower] = counts.get(lower, 0) + 1
    return [[lower, counts[lower]] for lower in sorted(counts)]
