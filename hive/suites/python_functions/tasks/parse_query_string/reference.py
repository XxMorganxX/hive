from urllib.parse import unquote


def parse_query_string(query: str) -> dict[str, list[str]]:
    if query.startswith("?"):
        query = query[1:]
    result: dict[str, list[str]] = {}
    for piece in query.split("&"):
        if not piece:
            continue
        key, _, value = piece.partition("=")
        decoded_key = unquote(key.replace("+", " "))
        result.setdefault(decoded_key, []).append(unquote(value.replace("+", " ")))
    return result
