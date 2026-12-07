"""Building the recipient list for the weekly newsletter."""

MAX_SOFT_BOUNCES = 3


def normalize_email(address: str) -> str:
    """Addresses are compared without surrounding spaces and ignoring case."""
    return address.strip().lower()


def looks_valid(address: str) -> bool:
    """One '@' with something before it, and a domain that has a dot that is neither its
    first nor its last character."""
    local, at, domain = address.partition("@")
    if not at or not local or "@" in domain:
        return False
    return "." in domain and not domain.startswith(".") and not domain.endswith(".")


def is_deliverable(contact: dict, suppressed: set[str]) -> bool:
    """A contact gets the newsletter unless they unsubscribed, their address is invalid
    or on the suppression list, or it has soft-bounced MAX_SOFT_BOUNCES times or more."""
    if contact.get("unsubscribed", False):
        return False
    address = normalize_email(contact["email"])
    if not looks_valid(address) or address in suppressed:
        return False
    return contact.get("bounces", 0) < MAX_SOFT_BOUNCES


def build_audience(contacts: list[dict], suppressed: list[str]) -> dict:
    """Keep the contacts who should get this week's newsletter, in their original order.

    Each contact is {"email": str, "unsubscribed": bool (optional), "bounces": int (optional)}.
    The caller's list is left as it was.

    Returns {"recipients": [normalized addresses kept, in order],
             "dropped": number of contacts left out,
             "domains": {domain: number of recipients at that domain}}.
    """
    blocked = {normalize_email(address) for address in suppressed}
    audience = list(contacts)
    for contact in audience:
        if not is_deliverable(contact, blocked):
            audience.remove(contact)
    recipients = [normalize_email(contact["email"]) for contact in audience]
    domains: dict[str, int] = {}
    for address in recipients:
        domain = address.partition("@")[2]
        domains[domain] = domains.get(domain, 0) + 1
    return {"recipients": recipients, "dropped": len(contacts) - len(audience), "domains": domains}
