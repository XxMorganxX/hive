from collections import deque


def bipartite_groups(n: int, edges: list[list[int]]) -> list[list[int]] | None:
    neighbours: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges:
        neighbours[u].append(v)
        neighbours[v].append(u)
    side = [-1] * n
    group_a: list[int] = []
    group_b: list[int] = []
    # Starting each search at the lowest unvisited node puts the component's smallest node on side 0.
    for root in range(n):
        if side[root] != -1:
            continue
        side[root] = 0
        component = [root]
        queue = deque([root])
        while queue:
            node = queue.popleft()
            for neighbour in neighbours[node]:
                if side[neighbour] == -1:
                    side[neighbour] = 1 - side[node]
                    component.append(neighbour)
                    queue.append(neighbour)
                elif side[neighbour] == side[node]:
                    return None
        root_side = [node for node in component if side[node] == 0]
        other_side = [node for node in component if side[node] == 1]
        # Side 0 holds the smallest node, so it wins ties.
        larger, smaller = (root_side, other_side) if len(root_side) >= len(other_side) else (other_side, root_side)
        group_a.extend(larger)
        group_b.extend(smaller)
    return [sorted(group_a), sorted(group_b)]
