SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'"}
HEX_DIGITS = set("0123456789abcdefABCDEF")
HEX_ESCAPE_LENGTHS = {"x": 2, "u": 4}


def unescape_string(text: str) -> str:
    output: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        following = text[index + 1] if index + 1 < len(text) else ""
        if char != "\\":
            output.append(char)
            index += 1
        elif following in SIMPLE_ESCAPES:
            output.append(SIMPLE_ESCAPES[following])
            index += 2
        elif following in HEX_ESCAPE_LENGTHS:
            digits = text[index + 2 : index + 2 + HEX_ESCAPE_LENGTHS[following]]
            if len(digits) == HEX_ESCAPE_LENGTHS[following] and set(digits) <= HEX_DIGITS:
                output.append(chr(int(digits, 16)))
                index += 2 + len(digits)
            else:
                output.append("\\")
                index += 1
        else:
            output.append("\\")
            index += 1
    return "".join(output)
