def count_islands(grid: list[str]) -> int:
    seen: set[tuple[int, int]] = set()
    islands = 0
    for row, line in enumerate(grid):
        for column, cell in enumerate(line):
            if cell != "#" or (row, column) in seen:
                continue
            islands += 1
            # An explicit stack, so a large island never hits the recursion limit.
            stack = [(row, column)]
            seen.add((row, column))
            while stack:
                r, c = stack.pop()
                for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                    if 0 <= nr < len(grid) and 0 <= nc < len(grid[nr]) and grid[nr][nc] == "#" \
                            and (nr, nc) not in seen:
                        seen.add((nr, nc))
                        stack.append((nr, nc))
    return islands
