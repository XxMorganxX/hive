import re


def split_multipart_body(body: str, boundary: str) -> list[list]:
    delimiter = re.compile(r"(?:^|\r\n)--" + re.escape(boundary) + r"(--)?[ \t]*(?=\r\n|$)")
    parts, start = [], None
    for found in delimiter.finditer(body):
        if start is not None:
            parts.append(body[start:found.start()])
        if found.group(1):
            break
        start = found.end() + 2  # skip the CRLF that ends the delimiter line
    result = []
    for text in parts:
        if text.startswith("\r\n"):
            header_text, content = "", text[2:]
        else:
            header_text, content = text.split("\r\n\r\n", 1)
        headers, current = {}, []
        for line in header_text.split("\r\n") if header_text else []:
            if line[:1] in (" ", "\t"):
                current[-1][1] += line
            else:
                name, value = line.split(":", 1)
                current.append([name.lower(), value])
        for name, value in current:
            value = value.strip(" \t")
            headers[name] = f"{headers[name]}, {value}" if name in headers else value
        result.append([headers, content])
    return result
