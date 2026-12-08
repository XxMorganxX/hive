import unicodedata


def _clusters(word):
    clusters = []
    for ch in word:
        if clusters and unicodedata.combining(ch):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters


def _cluster_width(cluster):
    return 2 if unicodedata.east_asian_width(cluster[0]) in ("W", "F") else 1


def wrap_display_width(text: str, width: int) -> list[str]:
    lines = []
    current, current_width = "", 0
    for word in [w for w in text.split(" ") if w]:
        clusters = _clusters(word)
        word_width = sum(_cluster_width(c) for c in clusters)
        if word_width <= width:
            if current and current_width + 1 + word_width <= width:
                current += " " + word
                current_width += 1 + word_width
            else:
                if current:
                    lines.append(current)
                current, current_width = word, word_width
            continue
        if current:
            lines.append(current)
        current, current_width = "", 0
        for cluster in clusters:
            cw = _cluster_width(cluster)
            if current_width + cw > width:
                lines.append(current)
                current, current_width = "", 0
            current += cluster
            current_width += cw
    if current:
        lines.append(current)
    return lines
