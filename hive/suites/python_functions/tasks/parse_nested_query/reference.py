import re


def _decode(text: str) -> str:
    text = text.replace("+", " ")
    out = bytearray()
    i = 0
    while i < len(text):
        if text[i] == "%" and re.fullmatch(r"[0-9A-Fa-f]{2}", text[i + 1:i + 3]):
            out.append(int(text[i + 1:i + 3], 16))
            i += 3
        else:
            out.extend(text[i].encode("utf-8"))
            i += 1
    return out.decode("utf-8")


def parse_nested_query(query: str) -> dict:
    if query.startswith("?"):
        query = query[1:]
    result: dict = {}
    for piece in query.split("&"):
        if not piece:
            continue
        raw_key, _, raw_value = piece.partition("=")
        key, value = _decode(raw_key), _decode(raw_value)
        name, bracket, rest = key.partition("[")
        segments = re.findall(r"\[([^\[\]]*)\]", bracket + rest)
        path = [name] + segments
        container = result
        for position, segment in enumerate(path[:-1]):
            following = path[position + 1]
            if segment == "":
                # `[]` followed by one `[field]`: a list of dicts.
                if not container or following in container[-1]:
                    container.append({})
                container = container[-1]
                continue
            if segment not in container:
                container[segment] = [] if following == "" else {}
            container = container[segment]
        last = path[-1]
        if last == "":
            container.append(value)
        else:
            container[last] = value
    return result
