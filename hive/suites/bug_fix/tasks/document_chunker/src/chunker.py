"""Split a document into overlapping chunks for the search index."""

from windows import chunk_starts


def chunk_document(text: str, size: int, overlap: int = 0) -> list[dict]:
    """Overlapping chunks of `text`, in order.

    Chunk k starts at offset k * (size - overlap) and holds the `size` characters
    from there, or fewer for the last chunk. The last chunk is the first one that
    reaches the end of the text, so no chunk lies entirely inside the one before
    it. A text of `size` characters or fewer is a single chunk; an empty text has
    no chunks. Requires size >= 1 and 0 <= overlap < size.

    Each chunk is {"start": offset of its first character, "end": offset just past
    its last character, "line": 1-based line number of its first character,
    "text": the chunk's characters}.
    """
    chunks = []
    for start in chunk_starts(len(text), size, overlap):
        end = min(start + size, len(text))
        chunks.append({
            "start": start,
            "end": end,
            "line": text.count("\n", 0, start) + 1,
            "text": text[start:end],
        })
    return chunks
