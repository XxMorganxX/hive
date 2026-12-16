from collections import deque


def nearest_depot_map(grid: list[str]) -> list[str]:
    rows, cols = len(grid), len(grid[0]) if grid else 0
    letters = sorted({ch for row in grid for ch in row if ch.isupper()})
    # One breadth-first search per letter, starting from all of that letter's depots at once.
    distance = {}
    for letter in letters:
        dist = [[None] * cols for _ in range(rows)]
        queue = deque()
        for r in range(rows):
            for c in range(cols):
                if grid[r][c] == letter:
                    dist[r][c] = 0
                    queue.append((r, c))
        while queue:
            r, c = queue.popleft()
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= nr < rows and 0 <= nc < cols and grid[nr][nc] != "#" and dist[nr][nc] is None:
                    dist[nr][nc] = dist[r][c] + 1
                    queue.append((nr, nc))
        distance[letter] = dist
    out = []
    for r in range(rows):
        line = []
        for c in range(cols):
            ch = grid[r][c]
            if ch == "#" or ch.isupper():
                line.append(ch)
                continue
            reach = [(distance[x][r][c], x) for x in letters if distance[x][r][c] is not None]
            if not reach:
                line.append("-")
                continue
            best = min(d for d, _ in reach)
            nearest = [x for d, x in reach if d == best]
            line.append(nearest[0].lower() if len(nearest) == 1 else "*")
        out.append("".join(line))
    return out
