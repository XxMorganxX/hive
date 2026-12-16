import heapq

MOVES = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}


def drone_battery_route(grid: list[str], capacity: int) -> list | None:
    start = next((r, c) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "S")
    # Search the states (cell, charge). Moves and letters add up along a flight and the letters compare
    # by prefix, so Dijkstra on (moves, letters) finds each state's best way to be reached.
    heap = [(0, "", start, capacity)]
    best_at_goal: dict[int, tuple[int, str]] = {}
    done = set()
    while heap:
        moves, letters, cell, charge = heapq.heappop(heap)
        if (cell, charge) in done:
            continue
        done.add((cell, charge))
        if grid[cell[0]][cell[1]] == "G":
            best_at_goal.setdefault(charge, (moves, letters))
            continue  # the flight ends here
        if charge == 0:
            continue
        for letter, (dr, dc) in MOVES.items():
            r, c = cell[0] + dr, cell[1] + dc
            if not (0 <= r < len(grid) and 0 <= c < len(grid[0])) or grid[r][c] == "#":
                continue
            left = capacity if grid[r][c] == "C" else charge - 1
            if ((r, c), left) not in done:
                heapq.heappush(heap, (moves + 1, letters + letter, (r, c), left))
    if not best_at_goal:
        return None
    charge = max(best_at_goal)
    return [charge, *best_at_goal[charge]]
