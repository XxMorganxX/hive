def _tokens(pattern: str) -> list[tuple[str, bool]]:
    """The pattern as (char, special) pairs; an escaped character is never special."""
    tokens: list[tuple[str, bool]] = []
    index = 0
    while index < len(pattern):
        if pattern[index] == "\\" and index + 1 < len(pattern):
            tokens.append((pattern[index + 1], False))
            index += 2
        else:
            tokens.append((pattern[index], pattern[index] in "{},"))
            index += 1
    return tokens


def _matching_braces(tokens: list[tuple[str, bool]]) -> dict[int, int]:
    """Map the index of each matched "{" to the index of its "}"; unmatched braces are left out."""
    open_braces: list[int] = []
    closing: dict[int, int] = {}
    for index, (char, special) in enumerate(tokens):
        if special and char == "{":
            open_braces.append(index)
        elif special and char == "}" and open_braces:
            closing[open_braces.pop()] = index
    return closing


def expand_braces(pattern: str) -> list[str]:
    tokens = _tokens(pattern)
    closing = _matching_braces(tokens)

    def expand(start: int, end: int) -> list[str]:
        """Every expansion of tokens[start:end], which never splits a matched pair."""
        results = [""]
        index = start
        while index < end:
            char, special = tokens[index]
            if not (special and char == "{" and index in closing):
                results = [result + char for result in results]
                index += 1
                continue
            close = closing[index]
            # Split at the commas on this pair's own top level, skipping over nested pairs.
            pieces, piece_start, inner = [], index + 1, index + 1
            while inner < close:
                if inner in closing:
                    inner = closing[inner] + 1
                    continue
                if tokens[inner] == (",", True):
                    pieces.append((piece_start, inner))
                    piece_start = inner + 1
                inner += 1
            if pieces:
                pieces.append((piece_start, close))
                options = [option for piece in pieces for option in expand(*piece)]
            else:  # a literal pair: keep the braces, expand what is between them
                options = ["{" + option + "}" for option in expand(index + 1, close)]
            results = [result + option for result in results for option in options]
            index = close + 1
        return results

    return expand(0, len(tokens))
