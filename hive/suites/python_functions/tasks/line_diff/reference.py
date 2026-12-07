def _lines(text: str) -> list[str]:
    if text == "":
        return []
    pieces = text.split("\n")
    return pieces[:-1] if text.endswith("\n") else pieces


def _edit_script(a: list[str], b: list[str]) -> list[tuple[str, str]]:
    # lcs[i][j] is the LCS length of a[i:] and b[j:], filled from the ends backwards.
    lcs = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            lcs[i][j] = lcs[i + 1][j + 1] + 1 if a[i] == b[j] else max(lcs[i + 1][j], lcs[i][j + 1])
    script: list[tuple[str, str]] = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            script.append((" ", a[i]))
            i, j = i + 1, j + 1
        elif lcs[i + 1][j] >= lcs[i][j + 1]:
            script.append(("-", a[i]))
            i += 1
        else:
            script.append(("+", b[j]))
            j += 1
    script.extend(("-", line) for line in a[i:])
    script.extend(("+", line) for line in b[j:])
    return script


def _range(lines_before: int, count: int) -> str:
    if count == 0:
        return f"{lines_before},0"
    return f"{lines_before + 1}" if count == 1 else f"{lines_before + 1},{count}"


def line_diff(old: str, new: str, context: int = 3) -> list[str]:
    script = _edit_script(_lines(old), _lines(new))
    changes = [index for index, (marker, _) in enumerate(script) if marker != " "]
    if not changes:
        return []
    groups = [[changes[0], changes[0]]]
    for index in changes[1:]:
        if index - groups[-1][1] - 1 <= 2 * context:
            groups[-1][1] = index
        else:
            groups.append([index, index])
    output: list[str] = []
    for first, last in groups:
        start, end = max(0, first - context), min(len(script), last + context + 1)
        before, hunk = script[:start], script[start:end]
        old_range = _range(sum(m != "+" for m, _ in before), sum(m != "+" for m, _ in hunk))
        new_range = _range(sum(m != "-" for m, _ in before), sum(m != "-" for m, _ in hunk))
        output.append(f"@@ -{old_range} +{new_range} @@")
        output.extend(marker + line for marker, line in hunk)
    return output
