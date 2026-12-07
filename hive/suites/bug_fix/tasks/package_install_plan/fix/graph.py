"""Ordering the nodes of a dependency graph."""

import heapq


def dependency_order(dependencies: dict[str, set[str]]) -> list[str]:
    """Every node of the graph, each one after all the nodes it depends on.

    `dependencies` maps each node to the set of nodes it depends on; every node that is depended
    on appears as a key. The order is the unique one in which, at every step, the next node is
    the alphabetically first of the nodes whose dependencies have all been placed already. A
    cycle raises ValueError naming the nodes that could not be placed.
    """
    waiting_on = {node: set(needs) for node, needs in dependencies.items()}
    dependents: dict[str, list[str]] = {node: [] for node in dependencies}
    for node, needs in dependencies.items():
        for need in needs:
            dependents[need].append(node)

    # A heap, so the alphabetically first ready node is always taken next, including nodes
    # that became ready only after others were placed.
    ready = [node for node, needs in waiting_on.items() if not needs]
    heapq.heapify(ready)
    order = []
    while ready:
        node = heapq.heappop(ready)
        order.append(node)
        for dependent in sorted(dependents[node]):
            waiting_on[dependent].discard(node)
            if not waiting_on[dependent]:
                heapq.heappush(ready, dependent)

    if len(order) != len(dependencies):
        stuck = sorted(node for node in dependencies if node not in order)
        raise ValueError(f"dependency cycle among: {', '.join(stuck)}")
    return order
