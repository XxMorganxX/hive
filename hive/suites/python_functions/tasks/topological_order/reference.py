import heapq


def topological_order(tasks: list[str], dependencies: list[list[str]]) -> list[str] | None:
    # A repeated pair is the same constraint, so it is counted once.
    edges = {(before, after) for before, after in dependencies}
    waiting_on = {task: 0 for task in tasks}
    unlocks: dict[str, list[str]] = {task: [] for task in tasks}
    for before, after in edges:
        waiting_on[after] += 1
        unlocks[before].append(after)
    ready = [task for task, count in waiting_on.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        task = heapq.heappop(ready)
        order.append(task)
        for after in unlocks[task]:
            waiting_on[after] -= 1
            if waiting_on[after] == 0:
                heapq.heappush(ready, after)
    return order if len(order) == len(tasks) else None
