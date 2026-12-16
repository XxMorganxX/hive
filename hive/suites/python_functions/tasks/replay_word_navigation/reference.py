def _kind(ch):
    if ch == " ":
        return 0
    if ch.isalnum() or ch == "_":
        return 1
    return 2


def _word_left(text, i):
    while i > 0 and text[i - 1] == " ":
        i -= 1
    if i > 0:
        kind = _kind(text[i - 1])
        while i > 0 and _kind(text[i - 1]) == kind:
            i -= 1
    return i


def _word_right(text, i):
    while i < len(text) and text[i] == " ":
        i += 1
    if i < len(text):
        kind = _kind(text[i])
        while i < len(text) and _kind(text[i]) == kind:
            i += 1
    return i


def replay_word_navigation(commands: list[str]) -> str:
    text, cur = "", 0
    for command in commands:
        name, _, arg = command.partition(" ")
        if name == "type":
            text = text[:cur] + arg + text[cur:]
            cur += len(arg)
        elif name == "left":
            cur = max(0, cur - int(arg))
        elif name == "right":
            cur = min(len(text), cur + int(arg))
        elif name == "home":
            cur = 0
        elif name == "end":
            cur = len(text)
        elif name == "wleft":
            cur = _word_left(text, cur)
        elif name == "wright":
            cur = _word_right(text, cur)
        elif name == "wback":
            stop = _word_left(text, cur)
            text = text[:stop] + text[cur:]
            cur = stop
        elif name == "wdel":
            stop = _word_right(text, cur)
            text = text[:cur] + text[stop:]
    return text[:cur] + "|" + text[cur:]
