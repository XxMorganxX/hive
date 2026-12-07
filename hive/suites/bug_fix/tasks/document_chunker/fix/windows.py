"""Where the chunks of a text start."""


def chunk_starts(length: int, size: int, overlap: int) -> list[int]:
    """Start offsets of the chunks covering a text of `length` characters.

    Chunks are `size` characters long and each one starts `size - overlap`
    characters after the previous one, beginning at offset 0. The last chunk is the
    first one that reaches the end of the text, and it may be shorter than `size`.
    A text of `size` characters or fewer is one chunk; an empty text has none.
    """
    if size < 1:
        raise ValueError("size must be at least 1")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be at least 0 and smaller than size")
    step = size - overlap
    if length == 0:
        return []
    starts = [0]
    # Stop at the first chunk that reaches the end of the text.
    while starts[-1] + size < length:
        starts.append(starts[-1] + step)
    return starts
