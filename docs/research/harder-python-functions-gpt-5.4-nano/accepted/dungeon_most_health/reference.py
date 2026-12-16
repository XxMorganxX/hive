from collections import deque

MOVES = (("D", 1, 0), ("L", 0, -1), ("R", 0, 1), ("U", -1, 0))  # in letter order


def _after(cell: str, health: int, limit: int) -> int:
    if cell == "~":
        return health - 3
    if cell == "+":
        return min(limit, health - 1 + 4)
    return health - 1


def dungeon_most_health(dungeon: list[str], health: int, limit: int) -> list | None:
    rows, cols = len(dungeon), len(dungeon[0])
    start = next((r, c) for r, row in enumerate(dungeon) for c, ch in enumerate(row) if ch == "S")
    # Breadth-first search over (cell, health). Health rises at fountains, so it is not a distance that
    # only grows along a walk; every (cell, health) state is explored, and expanding moves in letter order
    # with FIFO makes each state's first discovery its fewest-moves, smallest-letters walk.
    first = (start, health)
    walks = {first: ""}
    queue = deque([first])
    at_exit = {}
    while queue:
        state = queue.popleft()
        (r, c), hp = state
        for letter, dr, dc in MOVES:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < rows and 0 <= nc < cols) or dungeon[nr][nc] == "#":
                continue
            left = _after(dungeon[nr][nc], hp, limit)
            if left < 1:
                continue
            nxt = ((nr, nc), left)
            if nxt in walks:
                continue
            walks[nxt] = walks[state] + letter
            if dungeon[nr][nc] == "E":
                at_exit[left] = walks[nxt]
                continue  # the walk ends here
            queue.append(nxt)
    if not at_exit:
        return None
    best = max(at_exit)
    return [best, len(at_exit[best]), at_exit[best]]
