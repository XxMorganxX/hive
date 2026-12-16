import heapq


def earliest_smallest_task_order(tasks: list[str], dependencies: list[list[str]]) -> list[str] | None:
    # Build the order backwards: on the reversed graph, always place the largest name that is free.
    # Reversing that gives the order that puts the smallest name as early as possible, then the next.
    followers = {task: set() for task in tasks}
    for before, after in dependencies:
        followers[before].add(after)
    remaining_followers = {task: len(followers[task]) for task in tasks}
    predecessors = {task: set() for task in tasks}
    for before, after in dependencies:
        predecessors[after].add(before)
    heap = [(_Reverse(task)) for task in tasks if remaining_followers[task] == 0]
    heapq.heapify(heap)
    backwards: list[str] = []
    while heap:
        task = heapq.heappop(heap).name
        backwards.append(task)
        for before in predecessors[task]:
            remaining_followers[before] -= 1
            if remaining_followers[before] == 0:
                heapq.heappush(heap, _Reverse(before))
    if len(backwards) != len(tasks):
        return None
    return backwards[::-1]


class _Reverse:
    def __init__(self, name: str):
        self.name = name

    def __lt__(self, other: "_Reverse") -> bool:
        return self.name > other.name
