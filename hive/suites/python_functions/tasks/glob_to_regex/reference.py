def glob_to_regex(pattern: str) -> str:
    """Translate a path glob into a Python regular expression string, by the stated rules."""

    def literal(char: str) -> str:
        if char == "_" or (char.isascii() and char.isalnum()):
            return char
        return "\\" + char

    def matching_brace(text: str, start: int) -> int:
        depth, i = 0, start
        while i < len(text):
            if text[i] == "\\":
                i += 2
                continue
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    def split_alternatives(body: str) -> list[str]:
        parts, depth, current, i = [], 0, "", 0
        while i < len(body):
            char = body[i]
            if char == "\\":
                current += body[i:i + 2]
                i += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            if char == "," and depth == 0:
                parts.append(current)
                current = ""
            else:
                current += char
            i += 1
        return parts + [current]

    def translate(text: str) -> str:
        out, i = [], 0
        while i < len(text):
            char = text[i]
            if char == "\\":
                out.append(literal(text[i + 1]) if i + 1 < len(text) else "\\\\")
                i += 2
            elif char == "*":
                run = i
                while run < len(text) and text[run] == "*":
                    run += 1
                out.append(".*" if run - i >= 2 else "[^/]*")
                i = run
            elif char == "?":
                out.append("[^/]")
                i += 1
            elif char == "[":
                j = i + 1
                negated = j < len(text) and text[j] in "!^"
                if negated:
                    j += 1
                close = text.find("]", j + 1) if j < len(text) else -1
                if close == -1:
                    out.append(literal("["))
                    i += 1
                    continue
                body, k, items = text[j:close], 0, []
                while k < len(body):
                    if k + 2 < len(body) and body[k + 1] == "-":
                        items.append(literal(body[k]) + "-" + literal(body[k + 2]))
                        k += 3
                    else:
                        items.append(literal(body[k]))
                        k += 1
                out.append(("[^/" if negated else "[") + "".join(items) + "]")
                i = close + 1
            elif char == "{":
                close = matching_brace(text, i)
                if close == -1:
                    out.append(literal("{"))
                    i += 1
                    continue
                alternatives = split_alternatives(text[i + 1:close])
                out.append("(?:" + "|".join(translate(alt) for alt in alternatives) + ")")
                i = close + 1
            else:
                out.append(literal(char))
                i += 1
        return "".join(out)

    return "^" + translate(pattern) + "$"
