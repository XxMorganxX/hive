"""Export address-book contacts as vCard 4.0 text."""

from vcard_text import content_line, escape_text, structured_value


def full_name(name: dict) -> str:
    """The display name: prefixes, given name, additional names and family name separated by
    spaces, then each suffix after ", ". Empty parts are left out."""
    words = [*name.get("prefixes", []), name.get("given", ""), *name.get("additional", []), name.get("family", "")]
    text = " ".join(word for word in words if word)
    for suffix in name.get("suffixes", []):
        text += ", " + suffix
    return text


def export_contact(contact: dict) -> str:
    """One contact as a vCard 4.0 card (RFC 6350).

    `contact` has:
        "name": {"family": str, "given": str, "additional": [str], "prefixes": [str],
                 "suffixes": [str]}; the lists may be missing or empty.
        "organization": optional [organization name, unit, sub-unit, ...].
        "phones": optional [[type, number], ...].
        "addresses": optional [{"type": str, "street": [line, ...], "locality": str,
                     "region": str, "postcode": str, "country": str}, ...]; missing fields
                     are empty.
        "note": optional str.

    The card holds, in this order: BEGIN, VERSION, FN (the full_name), N (components family,
    given, additional names, prefixes, suffixes), ORG (one component per entry of
    "organization", if there is one), a TEL line per phone, an ADR line per address
    (components post office box and extended address, both empty, then the street lines as the
    values of one component, locality, region, postcode, country), NOTE (if there is a note),
    and END. Every text value is written as described in vcard_text. Lines end with CRLF,
    the last one included, and are not folded.
    """
    name = contact["name"]
    lines = ["BEGIN:VCARD", "VERSION:4.0"]
    lines.append(content_line("FN", escape_text(full_name(name))))
    lines.append(content_line("N", structured_value([
        [name.get("family", "")] if name.get("family") else [],
        [name.get("given", "")] if name.get("given") else [],
        list(name.get("additional", [])),
        list(name.get("prefixes", [])),
        list(name.get("suffixes", [])),
    ])))
    if contact.get("organization"):
        lines.append(content_line("ORG", structured_value([[unit] for unit in contact["organization"]])))
    for phone_type, number in contact.get("phones", []):
        lines.append(content_line("TEL", escape_text(number), f"TYPE={phone_type}"))
    for address in contact.get("addresses", []):
        components = [[], [], list(address.get("street", []))]
        for field in ("locality", "region", "postcode", "country"):
            components.append([address[field]] if address.get(field) else [])
        lines.append(content_line("ADR", structured_value(components), f"TYPE={address.get('type', 'home')}"))
    if contact.get("note"):
        lines.append(content_line("NOTE", escape_text(contact["note"])))
    lines.append("END:VCARD")
    return "".join(line + "\r\n" for line in lines)
