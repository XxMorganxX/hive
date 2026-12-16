def balanced_justify(text: str, width: int) -> list[str]:
    words = text.split()
    n = len(words)
    if n == 0:
        return []
    INF = float("inf")
    best = [INF] * (n + 1)   # best[i]: least cost of breaking words[i:]
    nxt = [n] * (n + 1)
    best[n] = 0
    for i in range(n - 1, -1, -1):
        length = -1
        for j in range(i + 1, n + 1):
            length += len(words[j - 1]) + 1
            if length > width:
                break
            cost = 0 if j == n else (width - length) ** 2 + best[j]
            if cost <= best[i]:   # ties: the later break, so this line has more words
                best[i] = cost
                nxt[i] = j
    lines = []
    i = 0
    while i < n:
        j = nxt[i]
        line_words = words[i:j]
        if j == n:
            lines.append(" ".join(line_words))
        elif len(line_words) == 1:
            lines.append(line_words[0].ljust(width))
        else:
            gaps = len(line_words) - 1
            spaces = width - sum(len(w) for w in line_words)
            base, extra = divmod(spaces, gaps)
            parts = [line_words[0]]
            for g in range(gaps):
                parts.append(" " * (base + (1 if g >= gaps - extra else 0)))
                parts.append(line_words[g + 1])
            lines.append("".join(parts))
        i = j
    return lines
