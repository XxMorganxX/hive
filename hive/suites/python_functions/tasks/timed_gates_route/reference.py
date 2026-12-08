from collections import deque


def timed_gates_route(grid: list[str]) -> str | None:
    """Return the shortest, then alphabetically smallest, move string from S to T past timed gates."""
    rows, cols = len(grid), len(grid[0])
    start = target = None
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch == "S":
                start = (r, c)
            elif ch == "T":
                target = (r, c)

    def is_open(r, c, t):
        ch = grid[r][c]
        if ch == "#":
            return False
        if ch.isdigit():
            return (t // int(ch)) % 2 == 0
        return True

    period = 24
    steps = [("D", 1, 0), ("L", 0, -1), ("R", 0, 1), ("U", -1, 0), ("W", 0, 0)]
    seen = {(start, 0)}
    queue = deque([(start, 0, "")])
    while queue:
        (r, c), t, path = queue.popleft()
        for letter, dr, dc in steps:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols) or not is_open(nr, nc, t + 1):
                continue
            if (nr, nc) == target:
                return path + letter
            key = ((nr, nc), (t + 1) % period)
            if key not in seen:
                seen.add(key)
                queue.append(((nr, nc), t + 1, path + letter))
    return None
