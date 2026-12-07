import heapq


def cheapest_route(edges: list[list], start: str, goal: str) -> list | None:
    cheapest_edge: dict[tuple[str, str], int] = {}
    for source, target, cost in edges:
        key = (source, target)
        cheapest_edge[key] = min(cost, cheapest_edge.get(key, cost))
    outgoing: dict[str, list[tuple[str, int]]] = {}
    for (source, target), cost in cheapest_edge.items():
        outgoing.setdefault(source, []).append((target, cost))
    # Dijkstra on the whole ranking (cost, edge count, route). Extending two routes to the same
    # node by the same edge keeps their order, and never makes a route rank lower, so the first
    # time a node is popped its label is the best route to it under all three rules.
    best: dict[str, tuple[int, int, list[str]]] = {}
    frontier = [(0, 0, [start])]
    while frontier:
        cost, hops, route = heapq.heappop(frontier)
        node = route[-1]
        if node in best:
            continue
        best[node] = (cost, hops, route)
        if node == goal:
            return [cost, route]
        for target, edge_cost in outgoing.get(node, []):
            if target not in best:
                heapq.heappush(frontier, (cost + edge_cost, hops + 1, route + [target]))
    return None
