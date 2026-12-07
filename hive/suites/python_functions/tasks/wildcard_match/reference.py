def _tokens(pattern: str) -> list[tuple[str, str]]:
    """The pattern as (kind, char) tokens: kind is "any", "star" or "literal"."""
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            tokens.append(("literal", pattern[index + 1] if index + 1 < len(pattern) else "\\"))
            index += 2
            continue
        tokens.append(("star", char) if char == "*" else ("any", char) if char == "?" else ("literal", char))
        index += 1
    return tokens


def wildcard_match(pattern: str, text: str) -> bool:
    tokens = _tokens(pattern)
    # matches[j] is True when the tokens seen so far match text[:j].
    matches = [True] + [False] * len(text)
    for kind, char in tokens:
        if kind == "star":
            for j in range(1, len(text) + 1):
                matches[j] = matches[j] or matches[j - 1]
        else:
            for j in range(len(text), 0, -1):
                matches[j] = matches[j - 1] and (kind == "any" or text[j - 1] == char)
            matches[0] = False
    return matches[len(text)]
