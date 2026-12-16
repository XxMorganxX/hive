import heapq


def cheapest_bus_journey(trips: list[list], origin: str, destination: str, start: int, fare: int, window: int) -> list[int]:
    if origin == destination:
        return [0, start]
    by_stop = {}
    for trip in trips:
        by_stop.setdefault(trip[0], []).append(trip)
    # A state is everything that shapes the rest of the journey: the stop, the minute you are there and
    # the ticket's stamp (None while you hold no ticket). Costs only grow, so Dijkstra on cost is exact
    # over these full states; a smaller state would merge journeys whose futures differ.
    first = (origin, start, None)
    best = {first: 0}
    heap = [(0, start, 0, first)]
    counter = 1
    answer = None
    while heap:
        cost, _, _, state = heapq.heappop(heap)
        if best.get(state) != cost:
            continue
        if answer is not None and cost > answer[0]:
            break
        stop, minute, stamp = state
        if stop == destination:
            if answer is None or [cost, minute] < answer:
                answer = [cost, minute]
            continue
        for _, to_stop, depart, arrive in by_stop.get(stop, []):
            if depart < minute:
                continue
            if stamp is not None and depart < stamp + window:
                after, new_stamp = cost, stamp
            else:
                after, new_stamp = cost + fare, depart
            nxt = (to_stop, arrive, new_stamp)
            if nxt not in best or after < best[nxt]:
                best[nxt] = after
                heapq.heappush(heap, (after, arrive, counter, nxt))
                counter += 1
    return answer if answer is not None else []
