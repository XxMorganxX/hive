_NAMED = {0x22: '\\"', 0x5C: "\\\\", 0x0A: "\\n", 0x09: "\\t", 0x0D: "\\r"}
_OCTAL_DIGITS = b"01234567"


def c_string_literal_lines(text: str) -> list[str]:
    data = text.encode("utf-8")
    pieces: list[str] = []
    current = ""
    for i, byte in enumerate(data):
        if byte in _NAMED:
            current += _NAMED[byte]
        elif 0x20 <= byte <= 0x7E:
            current += chr(byte)
        else:
            following = data[i + 1] if i + 1 < len(data) else None
            if following is not None and following in _OCTAL_DIGITS:
                current += "\\%03o" % byte  # a shorter escape would swallow the digit after it
            else:
                current += "\\%o" % byte
        if byte == 0x0A:
            pieces.append(current)
            current = ""
    if current or not pieces:
        pieces.append(current)
    return ['"' + piece + '"' for piece in pieces]
