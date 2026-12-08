"""The help desk's search box.

Grammar of a query:

- Tokens are separated by spaces. A double-quoted phrase ("cash OR card") is one token,
  spaces and all; everything inside the quotes is part of the phrase, and a "-" right before
  the opening quote negates it. A query has no unclosed quote.
- The token OR, in capitals and unquoted, is an operator; every other token is a term (see
  terms.parse_term). "or" in lower case is an ordinary term.
- Terms joined by OR form a group: a ticket matches a group when it matches at least one of
  its terms. A term with no OR on either side is a group of its own.
- OR binds more tightly than the space between terms. A ticket matches the query when it
  matches every group. So `billing refund OR chargeback` means billing AND (refund OR
  chargeback), and `-tag:spam a OR -b` means (not tag spam) AND (a OR not b).
- An OR at the very start or end of the query, or right after another OR, joins nothing
  and is ignored. An empty query matches every ticket.
"""

from terms import parse_term, term_matches


def tokenize(query: str) -> list[str]:
    """Split on spaces, keeping each double-quoted phrase (with any leading "-") whole."""
    tokens, current, quoted = [], "", False
    for char in query:
        if char == '"':
            quoted = not quoted
            current += char
        elif char == " " and not quoted:
            if current:
                tokens.append(current)
            current = ""
        else:
            current += char
    if current:
        tokens.append(current)
    return tokens


def parse_query(query: str) -> list[list[dict]]:
    """The query's alternatives: each is a list of terms that must all match."""
    return [[parse_term(token) for token in tokenize(part)] for part in query.split(" OR ")]


def matching_ticket_ids(query: str, tickets: list[dict]) -> list[int]:
    """The ids of the tickets that match `query`, in the order given.

    Each ticket is {"id": int, "status": str, "tags": [str], "assignee": str, "text": str}.
    """
    alternatives = parse_query(query)
    return [ticket["id"] for ticket in tickets
            if any(all(term_matches(term, ticket) for term in terms) for terms in alternatives)]
