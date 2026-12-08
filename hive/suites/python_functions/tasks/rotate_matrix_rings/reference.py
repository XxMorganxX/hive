def rotate_matrix_rings(matrix: list[list[int]], k: int) -> list[list[int]]:
    """Rotate each concentric ring of the matrix k steps, alternating clockwise and counterclockwise."""
    rows = len(matrix)
    cols = len(matrix[0]) if rows else 0
    result = [list(row) for row in matrix]
    depth = 0
    while depth < rows - depth and depth < cols - depth:
        top, left, bottom, right = depth, depth, rows - 1 - depth, cols - 1 - depth
        # Ring cells in clockwise order from the ring's top-left corner.
        cells = [(top, c) for c in range(left, right + 1)]
        cells += [(r, right) for r in range(top + 1, bottom + 1)]
        if bottom > top:
            cells += [(bottom, c) for c in range(right - 1, left - 1, -1)]
        if right > left:
            cells += [(r, left) for r in range(bottom - 1, top, -1)]
        values = [matrix[r][c] for r, c in cells]
        shift = k if depth % 2 == 0 else -k
        for index, (r, c) in enumerate(cells):
            result[r][c] = values[(index - shift) % len(cells)]
        depth += 1
    return result
