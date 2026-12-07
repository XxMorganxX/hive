"""A small reader for the CSV files our spreadsheet tool exports (RFC 4180)."""

# States of the reader while it walks the text one character at a time.
FIELD_START = "field start"  # at the beginning of a field
UNQUOTED = "unquoted"  # inside a field that did not start with a quote
QUOTED = "quoted"  # inside a quoted field
QUOTE_IN_QUOTED = "quote in quoted"  # just read a quote inside a quoted field


def parse_csv(text: str) -> list[list[str]]:
    """Parse CSV text into a list of records, each a list of field strings.

    - A record ends at a line break, "\\n" or "\\r\\n". A "\\r" not followed by "\\n" is
      ordinary data.
    - Fields are separated by commas. A record with n commas outside quotes has n + 1
      fields; an empty field (between two commas, before the first comma or after the
      last one) is "".
    - A field that starts with a double quote is quoted: up to the closing quote, commas
      and line breaks are data and "" stands for one quote. A quoted field may be empty.
      After the closing quote only a comma, a line break or the end of the text may follow.
    - Blank lines (a line break straight after another line break, or at the very start)
      are skipped and produce no record.
    - A line break at the very end of the text ends the last record and does not start a
      new one. An empty text has no records.

    Raises ValueError for an unterminated quoted field or for text after a closing quote.
    """
    records: list[list[str]] = []
    record: list[str] = []
    field: list[str] = []
    state = FIELD_START
    # Whether the current record has begun. An empty field list cannot tell "no record
    # yet" from "the last field is empty", so the record has to be tracked separately.
    in_record = False
    index = 0
    while index < len(text):
        character = text[index]
        if text.startswith("\r\n", index):
            character, index = "\n", index + 1
        index += 1
        if character != "\n" or state == QUOTED:
            in_record = True

        if state == QUOTED:
            if character == '"':
                state = QUOTE_IN_QUOTED
            else:
                field.append(character)
            continue
        if state == QUOTE_IN_QUOTED and character == '"':
            field.append('"')
            state = QUOTED
            continue

        if character == ",":
            record.append("".join(field))
            field = []
            state = FIELD_START
        elif character == "\n":
            if in_record:
                record.append("".join(field))
                records.append(record)
            record, field = [], []
            state = FIELD_START
            in_record = False
        elif state == QUOTE_IN_QUOTED:
            raise ValueError(f"unexpected {character!r} after a closing quote at offset {index - 1}")
        elif state == FIELD_START and character == '"':
            state = QUOTED
        else:
            field.append(character)
            state = UNQUOTED

    if state == QUOTED:
        raise ValueError("unterminated quoted field at the end of the text")
    if in_record:
        record.append("".join(field))
        records.append(record)
    return records
