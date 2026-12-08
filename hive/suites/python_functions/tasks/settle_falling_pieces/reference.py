def settle_falling_pieces(grid: list[str]) -> list[str]:
    rows, columns = len(grid), len(grid[0])
    # Pieces are found once, before anything falls: a piece keeps its identity even if it later comes
    # to touch another piece of the same letter, and two separate groups of one letter are two pieces.
    owner: dict[tuple[int, int], int] = {}
    pieces: list[list[tuple[int, int]]] = []
    letters: list[str] = []
    for r in range(rows):
        for c in range(columns):
            if grid[r][c] in ".#" or (r, c) in owner:
                continue
            index, stack = len(pieces), [(r, c)]
            owner[(r, c)] = index
            cells = []
            while stack:
                cr, cc = stack.pop()
                cells.append((cr, cc))
                for nr, nc in ((cr + 1, cc), (cr - 1, cc), (cr, cc + 1), (cr, cc - 1)):
                    if 0 <= nr < rows and 0 <= nc < columns and (nr, nc) not in owner \
                            and grid[nr][nc] == grid[r][c]:
                        owner[(nr, nc)] = index
                        stack.append((nr, nc))
            pieces.append(cells)
            letters.append(grid[r][c])
    walls = {(r, c) for r in range(rows) for c in range(columns) if grid[r][c] == "#"}
    while True:
        occupied = {cell: i for i, cells in enumerate(pieces) for cell in cells}
        movers = [i for i, cells in enumerate(pieces)
                  if all(r + 1 < rows and (r + 1, c) not in walls
                         and occupied.get((r + 1, c), i) == i for r, c in cells)]
        if not movers:
            break
        for i in movers:  # every piece that can fall moves down one row at the same time
            pieces[i] = [(r + 1, c) for r, c in pieces[i]]
    out = [["#" if (r, c) in walls else "." for c in range(columns)] for r in range(rows)]
    for i, cells in enumerate(pieces):
        for r, c in cells:
            out[r][c] = letters[i]
    return ["".join(row) for row in out]
