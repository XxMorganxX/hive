def rotate_matrix_clockwise(matrix: list[list[int]]) -> list[list[int]]:
    # Reversing the rows and then transposing turns column j, read bottom-up, into row j.
    return [list(column) for column in zip(*reversed(matrix))]
