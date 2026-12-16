import re


def _scalar(text):
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    if text in ("null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    if re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    return text


def _is_sequence(content):
    return content == "-" or content.startswith("- ")


def _key_split(content):
    at = content.find(":")
    if at < 0 or (at + 1 < len(content) and content[at + 1] != " "):
        return None
    return content[:at].strip(), content[at + 1:].strip()


def parse_yaml_subset(text: str) -> object:
    lines = [(len(raw) - len(raw.lstrip(" ")), raw.strip(" "))
             for raw in text.split("\n") if raw.strip(" ") and not raw.lstrip(" ").startswith("#")]
    if not lines:
        return None

    def block(i):
        n = lines[i][0]
        if _is_sequence(lines[i][1]):
            items = []
            while i < len(lines) and lines[i][0] == n and _is_sequence(lines[i][1]):
                after_dash = lines[i][1][1:]
                rest = after_dash.strip(" ")
                if not rest:
                    item, i = block(i + 1)
                elif _is_sequence(rest) or _key_split(rest):
                    lines[i] = (n + 1 + len(after_dash) - len(after_dash.lstrip(" ")), rest)
                    item, i = block(i)
                else:
                    item, i = _scalar(rest), i + 1
                items.append(item)
            return items, i
        mapping = {}
        while i < len(lines) and lines[i][0] == n and not _is_sequence(lines[i][1]):
            key, value = _key_split(lines[i][1])
            i += 1
            if value:
                mapping[key] = _scalar(value)
            elif i < len(lines) and (lines[i][0] > n or (lines[i][0] == n and _is_sequence(lines[i][1]))):
                mapping[key], i = block(i)
            else:
                mapping[key] = None
        return mapping, i

    return block(0)[0]
