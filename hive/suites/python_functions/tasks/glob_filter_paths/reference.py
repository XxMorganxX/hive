def _tokens(seg):
    toks = []
    i = 0
    while i < len(seg):
        c = seg[i]
        if c == "\\":
            if i + 1 < len(seg):
                toks.append(("lit", seg[i + 1]))
                i += 2
            else:
                toks.append(("lit", "\\"))
                i += 1
        elif c == "*":
            toks.append(("star",))
            i += 1
        elif c == "?":
            toks.append(("one",))
            i += 1
        elif c == "[":
            j = i + 1
            neg = False
            if j < len(seg) and seg[j] == "!":
                neg = True
                j += 1
            items = []
            first = True
            closed = False
            while j < len(seg):
                ch = seg[j]
                if ch == "]" and not first:
                    closed = True
                    break
                if ch == "\\" and j + 1 < len(seg):
                    ch = seg[j + 1]
                    j += 1
                if j + 2 < len(seg) and seg[j + 1] == "-" and seg[j + 2] != "]":
                    hi = seg[j + 2]
                    if hi == "\\" and j + 3 < len(seg):
                        hi = seg[j + 3]
                        j += 1
                    items.append((ch, hi))
                    j += 3
                else:
                    items.append((ch, ch))
                    j += 1
                first = False
            if closed:
                toks.append(("cls", neg, items))
                i = j + 1
            else:
                toks.append(("lit", "["))
                i += 1
        else:
            toks.append(("lit", c))
            i += 1
    return toks


def _split(pattern):
    segs, cur, i = [], "", 0
    while i < len(pattern):
        if pattern[i] == "\\" and i + 1 < len(pattern):
            cur += pattern[i : i + 2]
            i += 2
        elif pattern[i] == "/":
            segs.append(cur)
            cur = ""
            i += 1
        else:
            cur += pattern[i]
            i += 1
    segs.append(cur)
    return segs


def _seg_match(toks, s):
    if s.startswith(".") and not (toks and toks[0] == ("lit", ".")):
        return False
    memo = {}

    def m(ti, si):
        key = (ti, si)
        if key in memo:
            return memo[key]
        if ti == len(toks):
            r = si == len(s)
        else:
            t = toks[ti]
            if t[0] == "star":
                r = m(ti + 1, si) or (si < len(s) and m(ti, si + 1))
            elif si == len(s):
                r = False
            elif t[0] == "one":
                r = m(ti + 1, si + 1)
            elif t[0] == "lit":
                r = t[1] == s[si] and m(ti + 1, si + 1)
            else:
                hit = any(lo <= s[si] <= hi for lo, hi in t[2])
                r = (hit != t[1]) and m(ti + 1, si + 1)
        memo[key] = r
        return r

    return m(0, 0)


def glob_filter_paths(pattern: str, paths: list[str]) -> list[str]:
    psegs = [None if seg == "**" else _tokens(seg) for seg in _split(pattern)]

    def match(parts):
        memo = {}

        def m(pi, si):
            if (pi, si) in memo:
                return memo[(pi, si)]
            if pi == len(psegs):
                r = si == len(parts)
            elif psegs[pi] is None:
                r = m(pi + 1, si) or (si < len(parts) and not parts[si].startswith(".") and m(pi, si + 1))
            else:
                r = si < len(parts) and _seg_match(psegs[pi], parts[si]) and m(pi + 1, si + 1)
            memo[(pi, si)] = r
            return r

        return m(0, 0)

    return [p for p in paths if match(p.split("/"))]
