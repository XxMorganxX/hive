def split_quoted_records(text: str) -> list[list]:
    records, fields, chars = [], [], []
    quoted_field = False
    in_quotes = False
    record_open = False

    def finish_field():
        nonlocal chars, quoted_field
        a, b = 0, len(chars)
        while a < b and chars[a] == (" ", False):
            a += 1
        while b > a and chars[b - 1] == (" ", False):
            b -= 1
        value = "".join(ch for ch, _ in chars[a:b])
        fields.append(value if value or quoted_field else None)
        chars, quoted_field = [], False

    i = 0
    while i < len(text):
        ch = text[i]
        record_open = True
        if ch == "\\":
            chars.append((text[i + 1], True) if i + 1 < len(text) else ("\\", True))
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
            quoted_field = True
        elif in_quotes:
            chars.append((ch, True))
        elif ch == ",":
            finish_field()
        elif ch == "\n":
            finish_field()
            records.append(fields)
            fields = []
            record_open = False
        else:
            chars.append((ch, False))
        i += 1
    if record_open:
        finish_field()
        records.append(fields)
    return records
