ENTITIES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}


def html_escape(text: str) -> str:
    pieces: list[str] = []
    for char in text:
        if char in ENTITIES:
            pieces.append(ENTITIES[char])
        elif ord(char) > 127:
            pieces.append(f"&#{ord(char)};")
        else:
            pieces.append(char)
    return "".join(pieces)
