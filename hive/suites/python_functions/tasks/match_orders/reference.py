def match_orders(orders: list[list]) -> dict:
    book: list[list] = []  # resting orders [id, side, price, remaining], in the order they entered
    trades: list[list] = []
    for order in orders:
        if order[0] == "cancel":
            book = [resting for resting in book if resting[0] != order[1]]
            continue
        order_id, side, price, remaining = order
        while remaining > 0:
            if side == "buy":
                candidates = [r for r in book if r[1] == "sell" and r[2] <= price]
                # min() keeps the first of equal prices, and the book is in entry order: time priority.
                best = min(candidates, key=lambda r: r[2], default=None)
            else:
                candidates = [r for r in book if r[1] == "buy" and r[2] >= price]
                best = max(candidates, key=lambda r: r[2], default=None)
            if best is None:
                break
            quantity = min(remaining, best[3])
            buy_id, sell_id = (order_id, best[0]) if side == "buy" else (best[0], order_id)
            trades.append([buy_id, sell_id, best[2], quantity])  # at the resting order's price
            remaining -= quantity
            best[3] -= quantity
            if best[3] == 0:
                book.remove(best)
        if remaining > 0:
            book.append([order_id, side, price, remaining])
    return {"trades": trades, "book": book}
