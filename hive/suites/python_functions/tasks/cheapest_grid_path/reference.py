def cheapest_grid_path(grid: list[list[int | None]]) -> list | None:
    rows, columns = len(grid), len(grid[0])
    # to_end[r][c] is the cheapest cost from (r, c) to the bottom-right corner, both cells included,
    # or None when walls cut (r, c) off. Costs to the end, rather than from the start, let the moves
    # be chosen front to back, which is what the tie rule needs: the first differing move decides.
    to_end: list[list[int | None]] = [[None] * columns for _ in range(rows)]
    for r in range(rows - 1, -1, -1):
        for c in range(columns - 1, -1, -1):
            if grid[r][c] is None:
                continue
            if (r, c) == (rows - 1, columns - 1):
                to_end[r][c] = grid[r][c]
                continue
            onward = [to_end[r + 1][c]] if r + 1 < rows else []
            onward += [to_end[r][c + 1]] if c + 1 < columns else []
            onward = [cost for cost in onward if cost is not None]
            if onward:
                to_end[r][c] = grid[r][c] + min(onward)
    if to_end[0][0] is None:
        return None
    moves = []
    r = c = 0
    while (r, c) != (rows - 1, columns - 1):
        # "D" < "R", so going down wins whenever it is still on a cheapest path.
        if r + 1 < rows and to_end[r + 1][c] == to_end[r][c] - grid[r][c]:
            moves.append("D")
            r += 1
        else:
            moves.append("R")
            c += 1
    return [to_end[0][0], "".join(moves)]
