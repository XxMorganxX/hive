from itertools import combinations

CLOSER_TO_OPENER = {")": "(", "]": "[", "}": "{"}


def _counted_bracket_positions(text: str) -> list[int]:
    positions = []
    quote = None  # None, "'" or '"'
    index = 0
    while index < len(text):
        char = text[index]
        if quote == "'":
            if char == "'":
                quote = None
        elif char == "\\":
            index += 1  # outside quotes and inside double quotes, a backslash hides the next character
        elif quote == '"':
            if char == '"':
                quote = None
        elif char in "'\"":
            quote = char
        elif char in "()[]{}":
            positions.append(index)
        index += 1
    return positions


def _is_balanced(brackets: list[str]) -> bool:
    open_brackets = []
    for char in brackets:
        if char in "([{":
            open_brackets.append(char)
        elif not open_brackets or open_brackets.pop() != CLOSER_TO_OPENER[char]:
            return False
    return not open_brackets


def minimal_bracket_deletions(text: str) -> list[int]:
    positions = _counted_bracket_positions(text)
    for size in range(len(positions) + 1):
        # combinations() yields index tuples in lexicographic order, so the first hit is the smallest.
        for deleted in combinations(positions, size):
            removed = set(deleted)
            if _is_balanced([text[p] for p in positions if p not in removed]):
                return list(deleted)
    return positions
