"""Split a long notification into numbered parts for a carrier with a length limit."""

SUFFIX_FORMAT = " ({index}/{total})"


def _suffix(index: int, total: int) -> str:
    return SUFFIX_FORMAT.format(index=index, total=total)


def split_message(text: str, limit: int) -> list[str]:
    """The parts to send for `text`, when no part may be longer than `limit` characters.

    A text of at most `limit` characters is sent as it is, as a single part with no
    suffix. A longer text is cut into n parts numbered 1 to n, and part i ends with
    the suffix " (i/n)", which counts towards the limit like any other character, so
    part 3 of 12 ends with " (3/12)". The parts are cut as follows:

    - n is the smallest number of parts that can carry the whole text this way;
    - the text is filled into the parts in order, greedily: each part takes as many
      of the remaining characters as fit beside its own suffix, so every part except
      the last is exactly `limit` characters long;
    - joining the parts with their suffixes removed gives back the text exactly.

    Characters are counted as Python counts them (len). Raises ValueError when the
    limit leaves no room for text beside a suffix.
    """
    if len(text) <= limit:
        return [text]
    # Suffix widths depend on n, and n depends on how much text each part carries.
    # Assume n has `digits` digits, cut greedily, and accept the first assumption the
    # resulting part count agrees with; more digits never give fewer parts.
    digits = 1
    while True:
        chunks = _greedy_chunks(text, limit, digits)
        if len(str(len(chunks))) <= digits:
            total = len(chunks)
            return [chunk + _suffix(index, total) for index, chunk in enumerate(chunks, start=1)]
        digits += 1


def _greedy_chunks(text: str, limit: int, total_digits: int) -> list[str]:
    """Cut `text` greedily, assuming the part count is written with `total_digits` digits."""
    chunks = []
    start = 0
    while start < len(text):
        index = len(chunks) + 1
        room = limit - len(_suffix(index, 10 ** (total_digits - 1)))
        if room < 1:
            raise ValueError(f"a limit of {limit} leaves no room for text")
        chunks.append(text[start:start + room])
        start += room
    return chunks
