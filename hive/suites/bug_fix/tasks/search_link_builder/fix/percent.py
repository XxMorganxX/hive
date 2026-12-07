"""Percent-encoding for URL query components (RFC 3986, sections 2.1 to 2.3)."""

# RFC 3986 section 2.3: these never need encoding anywhere in a URI.
UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def percent_encode(text: str) -> str:
    """Encode text for use as a query name or value.

    Unreserved characters are kept as they are. Every other character is encoded as
    UTF-8 and each of its bytes is written as "%" and two uppercase hex digits, so a
    space becomes "%20", "&" becomes "%26" and "é" becomes "%C3%A9".
    """
    pieces = []
    for character in text:
        if character in UNRESERVED:
            pieces.append(character)
        else:
            pieces.extend(f"%{byte:02X}" for byte in character.encode("utf-8"))
    return "".join(pieces)
