from collections import deque


def widest_route(links: list[list], start: str, goal: str) -> list | None:
    # Best capacity between each pair of neighbours: parallel links collapse to the widest one.
    best: dict[str, dict[str, int]] = {}
    for a, b, capacity in links:
        for x, y in ((a, b), (b, a)):
            best.setdefault(x, {})
            best[x][y] = max(best[x].get(y, 0), capacity)
    if start not in best or goal not in best:
        return None

    def hops_to_goal(floor: int) -> dict[str, int]:
        # Breadth-first search from the goal over links of at least `floor` capacity.
        distance = {goal: 0}
        queue = deque([goal])
        while queue:
            node = queue.popleft()
            for neighbour, capacity in best[node].items():
                if capacity >= floor and neighbour not in distance:
                    distance[neighbour] = distance[node] + 1
                    queue.append(neighbour)
        return distance

    # The route's capacity is the largest floor at which start and goal are still connected.
    for floor in sorted({c for row in best.values() for c in row.values()}, reverse=True):
        distance = hops_to_goal(floor)
        if start in distance:
            break
    else:
        return None
    # Fewest links, then the smallest name at each step: every candidate list has the same length,
    # so choosing the smallest next name that stays on a shortest route gives the smallest list.
    route = [start]
    while route[-1] != goal:
        here = route[-1]
        route.append(min(n for n, c in best[here].items()
                         if c >= floor and distance.get(n) == distance[here] - 1))
    return [floor, route]
