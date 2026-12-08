from functools import lru_cache


def inline_char_diff(a: str, b: str) -> str:
    """Mark up the edits that turn a into b: fewest edits, then fewest groups, then smallest string."""
    closing = {"keep": "", "delete": "-]", "insert": "+}"}
    opening = {"delete": "[-", "insert": "{+"}

    @lru_cache(maxsize=None)
    def best(i: int, j: int, previous: str) -> tuple[int, int, str]:
        if i == len(a) and j == len(b):
            return (0, 0, closing[previous])
        options = []
        if i < len(a) and j < len(b) and a[i] == b[j]:
            edits, groups, text = best(i + 1, j + 1, "keep")
            options.append((edits, groups, closing[previous] + a[i] + text))
        for kind, ni, nj, char in (("delete", i + 1, j, a[i:i + 1]), ("insert", i, j + 1, b[j:j + 1])):
            if not char:
                continue
            edits, groups, text = best(ni, nj, kind)
            if previous == kind:
                options.append((edits + 1, groups, char + text))
            else:
                options.append((edits + 1, groups + 1, closing[previous] + opening[kind] + char + text))
        return min(options)

    return best(0, 0, "keep")[2]
