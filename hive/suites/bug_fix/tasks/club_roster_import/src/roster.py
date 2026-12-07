"""Importing the club's sign-up sheet into the member roster."""

from tsv import read_rows

REQUIRED_COLUMNS = ("name", "email")
OPTIONAL_COLUMNS = ("team", "phone")
UNASSIGNED_TEAM = "unassigned"


def _valid_email(text: str) -> bool:
    local, at, domain = text.partition("@")
    return bool(local) and bool(at) and "." in domain and " " not in text


def import_roster(tsv_text: str) -> dict:
    """Turn the sign-up sheet export into roster entries.

    The first row is the header. Column names are matched after trimming and lowercasing,
    in any order; "name" and "email" are required, "team" and "phone" are optional, and
    any other column is ignored. Every later row is one sign-up.

    A row is rejected, and counted in "rejected", when it does not have exactly as many
    fields as the header, when its name is empty, or when its email is not of the form
    local@domain with a "." in the domain and no spaces. Emails are stored lowercased.
    An empty or missing team becomes UNASSIGNED_TEAM; an empty or missing phone is None.
    If the same email signs up twice, the later row replaces the earlier one.

    Returns:
        {
            "members": [{"name": str, "email": str, "team": str, "phone": str | None}, ...]
                       in the order each email first appeared,
            "rejected": int,
            "teams": {team: number of members, ...} with the teams in sorted order,
        }
    Raises ValueError if a required column is missing from the header.
    """
    rows = read_rows(tsv_text)
    if not rows:
        raise ValueError("the export is empty")
    header = [name.strip().lower() for name in rows[0]]
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        raise ValueError(f"missing column(s): {', '.join(missing)}")

    members: dict[str, dict] = {}
    rejected = 0
    for row in rows[1:]:
        if len(row) != len(header):
            rejected += 1
            continue
        record = dict(zip(header, row))
        name = record["name"]
        email = record["email"].lower()
        if not name or not _valid_email(email):
            rejected += 1
            continue
        members[email] = {
            "name": name,
            "email": email,
            "team": record.get("team") or UNASSIGNED_TEAM,
            "phone": record.get("phone") or None,
        }

    teams: dict[str, int] = {}
    for member in members.values():
        teams[member["team"]] = teams.get(member["team"], 0) + 1
    return {"members": list(members.values()), "rejected": rejected, "teams": dict(sorted(teams.items()))}
