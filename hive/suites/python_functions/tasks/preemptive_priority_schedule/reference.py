def preemptive_priority_schedule(jobs: list[list]) -> list[list]:
    remaining = {name: duration for name, _, duration, _ in jobs}
    rank = {name: (priority, arrival, name) for name, arrival, _, priority in jobs}
    arrivals = sorted({arrival for _, arrival, _, _ in jobs})
    segments: list[list] = []
    time = 0
    while any(remaining.values()):
        available = [name for name, arrival, _, _ in jobs if arrival <= time and remaining[name]]
        if not available:
            time = min(a for a in arrivals if a > time)  # idle until the next arrival
            continue
        running = min(available, key=rank.__getitem__)
        # The choice can only change when this job finishes or another job arrives.
        next_arrival = min((a for a in arrivals if a > time), default=None)
        stop = time + remaining[running]
        if next_arrival is not None and next_arrival < stop:
            stop = next_arrival
        remaining[running] -= stop - time
        if segments and segments[-1][0] == running and segments[-1][2] == time:
            segments[-1][2] = stop  # an arrival that does not outrank it leaves the stretch unbroken
        else:
            segments.append([running, time, stop])
        time = stop
    return segments
