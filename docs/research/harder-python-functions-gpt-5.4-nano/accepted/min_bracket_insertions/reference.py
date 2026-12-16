from functools import lru_cache

OPENER = {")": "(", "]": "[", "}": "{"}


def min_bracket_insertions(text: str) -> int:
    brackets = "".join(ch for ch in text if ch in "()[]{}")

    @lru_cache(maxsize=None)
    def cost(i: int, j: int) -> int:
        """Fewest insertions that balance brackets[i:j + 1]."""
        if i > j:
            return 0
        # The first bracket gets a new partner inserted for it...
        best = cost(i + 1, j) + 1
        # ...or, if it opens, it is matched with a later closing bracket of its kind.
        if brackets[i] in "([{":
            for k in range(i + 1, j + 1):
                if OPENER.get(brackets[k]) == brackets[i]:
                    best = min(best, cost(i + 1, k - 1) + cost(k + 1, j))
        return best

    return cost(0, len(brackets) - 1)
