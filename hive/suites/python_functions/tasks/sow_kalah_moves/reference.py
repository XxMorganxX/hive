def sow_kalah_moves(pits: int, seeds: int, moves: list[int]) -> list:
    """Play Kalah moves; return [south_pits, south_store, north_pits, north_store, to_move]."""
    n = pits
    # board positions 0..n-1 south pits, n south store, n+1..2n north pits, 2n+1 north store
    board = [seeds] * n + [0] + [seeds] * n + [0]
    size = 2 * n + 2
    player = 0  # 0 south, 1 north
    over = False
    for move in moves:
        if over:
            break
        base = 0 if player == 0 else n + 1
        own_store = base + n
        other_store = (n + 1 + n) if player == 0 else n
        start = base + move - 1
        if board[start] == 0:
            continue
        hand = board[start]
        board[start] = 0
        pos = start
        while hand:
            pos = (pos + 1) % size
            if pos == other_store:
                continue
            board[pos] += 1
            hand -= 1
        if pos == own_store:
            pass
        else:
            if base <= pos < own_store and board[pos] == 1:
                opposite = 2 * n - pos
                if board[opposite] > 0:
                    board[own_store] += board[opposite] + 1
                    board[opposite] = 0
                    board[pos] = 0
            player = 1 - player
        if sum(board[0:n]) == 0 or sum(board[n + 1:2 * n + 1]) == 0:
            board[n] += sum(board[0:n])
            board[2 * n + 1] += sum(board[n + 1:2 * n + 1])
            for i in list(range(0, n)) + list(range(n + 1, 2 * n + 1)):
                board[i] = 0
            over = True
    to_move = None if over else ("south" if player == 0 else "north")
    return [board[0:n], board[n], board[n + 1:2 * n + 1], board[2 * n + 1], to_move]
