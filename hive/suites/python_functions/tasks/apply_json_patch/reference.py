import copy


class _Failed(Exception):
    pass


def _tokens(pointer: str) -> list[str]:
    # Decode "~1" before "~0", so "~01" becomes "~1" and never "/".
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer.split("/")[1:]]


def _index(items: list, token: str, inserting: bool) -> int:
    if inserting and token == "-":
        return len(items)
    if not token.isdigit() or (token[0] == "0" and token != "0") or int(token) > len(items) - (not inserting):
        raise _Failed
    return int(token)


def _parent(doc, tokens):
    node = doc
    for token in tokens[:-1]:
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list):
            node = node[_index(node, token, False)]
        else:
            raise _Failed
    if not isinstance(node, (dict, list)):
        raise _Failed
    return node, tokens[-1]


def _get(doc, tokens, remove=False):
    if not tokens:
        if remove:
            raise _Failed
        return doc
    node, key = _parent(doc, tokens)
    if isinstance(node, list):
        key = _index(node, key, False)
    elif key not in node:
        raise _Failed
    return node.pop(key) if remove else node[key]


def _set(doc, tokens, value, inserting):
    if not tokens:
        return value
    node, key = _parent(doc, tokens)
    if isinstance(node, dict):
        if not inserting and key not in node:
            raise _Failed
        node[key] = value
    elif inserting:
        node.insert(_index(node, key, True), value)
    else:
        node[_index(node, key, False)] = value
    return doc


def apply_json_patch(document, patch: list[dict]):
    doc = copy.deepcopy(document)
    try:
        for op in patch:
            kind, path = op["op"], _tokens(op["path"])
            if kind in ("add", "replace"):
                doc = _set(doc, path, copy.deepcopy(op["value"]), kind == "add")
            elif kind == "remove":
                _get(doc, path, remove=True)
            elif kind == "test" and _get(doc, path) != op["value"]:
                raise _Failed
            elif kind == "move":
                source = _tokens(op["from"])
                if path == source:
                    _get(doc, source)  # must exist; otherwise nothing changes
                elif path[: len(source)] == source:
                    raise _Failed  # a value cannot move into itself
                else:
                    doc = _set(doc, path, _get(doc, source, remove=True), True)
    except _Failed:
        return None
    return doc
