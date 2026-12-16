def _split_outside_quotes(text, separator):
    parts, buffer = [], []
    in_quotes = escaped = False
    for ch in text:
        if in_quotes:
            buffer.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_quotes = False
        elif ch == '"':
            in_quotes = True
            buffer.append(ch)
        elif ch == separator:
            parts.append("".join(buffer))
            buffer = []
        else:
            buffer.append(ch)
    parts.append("".join(buffer))
    return parts


def _unquote(value):
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        out, i, inner = [], 0, value[1:-1]
        while i < len(inner):
            if inner[i] == "\\" and i + 1 < len(inner):
                i += 1
            out.append(inner[i])
            i += 1
        return "".join(out)
    return value


def _weight(value):
    whole, _, fraction = value.partition(".")
    return int(whole) * 1000 + int((fraction + "000")[:3])


def rank_accept_header(header: str) -> list[list]:
    ranked = []
    for position, element in enumerate(_split_outside_quotes(header, ",")):
        pieces = _split_outside_quotes(element, ";")
        media = pieces[0].strip().lower()
        if not media:
            continue
        kept, weight = [], 1000
        for piece in pieces[1:]:
            name, _, value = piece.partition("=")
            name, value = name.strip().lower(), value.strip()
            if name == "q":
                weight = _weight(value)
                break
            kept.append(name + "=" + _unquote(value))
        if weight == 0:
            continue
        main, _, sub = media.partition("/")
        if main == "*":
            specificity = 0
        elif sub == "*":
            specificity = 1
        else:
            specificity = 3 if kept else 2
        text = media + "".join(";" + p for p in kept)
        ranked.append((-weight, -specificity, position, text, weight))
    ranked.sort()
    return [[text, weight] for _, _, _, text, weight in ranked]
