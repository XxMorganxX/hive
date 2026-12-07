def smallest_lcs(a: str, b: str) -> str:
    # longest[i][j] is the LCS length of the suffixes a[i:] and b[j:].
    longest = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            if a[i] == b[j]:
                longest[i][j] = longest[i + 1][j + 1] + 1
            else:
                longest[i][j] = max(longest[i + 1][j], longest[i][j + 1])
    # All answers have the same length, so build it greedily: take the smallest character
    # whose first occurrence in both suffixes still leaves room for a longest completion.
    # Using the first occurrence is safe because it leaves the most characters to follow.
    result = []
    i = j = 0
    remaining = longest[0][0]
    while remaining:
        for char in sorted(set(a[i:]) & set(b[j:])):
            p, q = a.index(char, i), b.index(char, j)
            if longest[p + 1][q + 1] == remaining - 1:
                result.append(char)
                i, j, remaining = p + 1, q + 1, remaining - 1
                break
    return "".join(result)
