import re

TRUE_WORDS = {"true", "yes", "on"}
FALSE_WORDS = {"false", "no", "off"}


def _strip_inline_comment(piece: str) -> str:
    in_quotes = False
    index = 0
    while index < len(piece):
        char = piece[index]
        if in_quotes:
            if char == "\\":
                index += 1
            elif char == '"':
                in_quotes = False
        elif char == '"':
            in_quotes = True
        elif char in ";#" and index > 0 and piece[index - 1] in " \t":
            return piece[:index]
        index += 1
    return piece


def _typed(raw: str):
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return re.sub(r'\\(["\\])', r"\1", raw[1:-1])
    if raw.lower() in TRUE_WORDS:
        return True
    if raw.lower() in FALSE_WORDS:
        return False
    if re.fullmatch(r"[+-]?[0-9]+", raw):
        return int(raw)
    return raw


def parse_ini_config(text: str) -> dict:
    result: dict = {}
    section = ""
    open_key = None  # the key whose value a continuation line would extend
    pieces: list[str] = []

    def finish():
        if open_key is not None:
            result.setdefault(section, {})[open_key] = _typed(" ".join(p for p in pieces if p))

    for line in text.split("\n"):
        stripped = line.strip(" \t")
        if stripped == "" or stripped[0] in ";#":
            finish()
            open_key = None
            continue
        if line[0] in " \t" and open_key is not None:
            pieces.append(_strip_inline_comment(line).strip(" \t"))
            continue
        finish()
        open_key = None
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip(" \t").lower()
            result.setdefault(section, {})
            continue
        split_at = min((stripped.find(c) for c in "=:" if c in stripped), default=-1)
        if split_at == -1:
            continue
        open_key = stripped[:split_at].strip(" \t").lower()
        pieces = [_strip_inline_comment(stripped[split_at + 1 :]).strip(" \t")]
    finish()
    return result
