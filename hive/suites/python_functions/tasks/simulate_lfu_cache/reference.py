def simulate_lfu_cache(capacity: int, requests: list[str]) -> dict:
    use_count: dict[str, int] = {}
    last_request: dict[str, int] = {}
    hits = misses = 0
    evicted: list[str] = []
    for time, key in enumerate(requests):
        if key in use_count:
            hits += 1
            use_count[key] += 1
            last_request[key] = time
            continue
        misses += 1
        if capacity == 0:
            continue
        if len(use_count) == capacity:
            # Ties on the count go to the oldest most recent request, not the oldest insertion.
            victim = min(use_count, key=lambda k: (use_count[k], last_request[k]))
            evicted.append(victim)
            del use_count[victim], last_request[victim]
        use_count[key] = 1
        last_request[key] = time
    return {"hits": hits, "misses": misses, "evicted": evicted, "contents": sorted(use_count)}
