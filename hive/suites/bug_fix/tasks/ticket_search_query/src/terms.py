"""Single search terms and how they match a ticket."""

FIELDS = ("status", "tag", "assignee")


def parse_term(token: str) -> dict:
    """One term from one token: a leading "-" negates it; a quoted token is a phrase;
    "field:value" with a known field (case-insensitive) is a field term."""
    negated = token.startswith("-") and len(token) > 1
    if negated:
        token = token[1:]
    if len(token) >= 2 and token.startswith('"') and token.endswith('"'):
        return {"kind": "text", "value": token[1:-1].lower(), "negated": negated}
    field, colon, value = token.partition(":")
    if colon and field.lower() in FIELDS and value:
        return {"kind": field.lower(), "value": value.lower(), "negated": negated}
    return {"kind": "text", "value": token.lower(), "negated": negated}


def term_matches(term: dict, ticket: dict) -> bool:
    """Text terms match when their value occurs anywhere in the ticket's text, ignoring case.
    "tag" matches when the ticket has that tag; "status" and "assignee" when the ticket's
    value is equal, ignoring case. A negated term matches exactly when the term would not."""
    if term["kind"] == "text":
        found = term["value"] in ticket["text"].lower()
    elif term["kind"] == "tag":
        found = term["value"] in [tag.lower() for tag in ticket["tags"]]
    else:
        found = ticket[term["kind"]].lower() == term["value"]
    return found != term["negated"]
