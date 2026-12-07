"""Grade-band report for one test: how many students fall in each band."""

from sorted_search import count_between, first_index_at_least


def band_report(scores: list[float], bands: list[dict], pass_mark: float) -> dict:
    """Count the students in each band and how many reached the pass mark.

    scores:    one score per student, in any order.
    bands:     dicts with "name", "low" and "high". A band holds every score s with
               low <= s <= high (both limits inclusive). Bands do not overlap.
    pass_mark: a student passes with a score >= pass_mark.

    Returns:
        {
            "counts": {band name: number of scores in the band, for every band},
            "unbanded": number of scores that are in no band,
            "passed": number of scores >= pass_mark,
            "students": number of scores,
        }
    """
    ordered = sorted(scores)
    counts = {band["name"]: count_between(ordered, band["low"], band["high"]) for band in bands}
    passed = len(ordered) - first_index_at_least(ordered, pass_mark)
    return {
        "counts": counts,
        "unbanded": len(ordered) - sum(counts.values()),
        "passed": passed,
        "students": len(ordered),
    }
