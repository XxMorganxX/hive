"""Reference answer for support_ticket_team_closures: run with the task's files/ tree as the working directory.

Join each ticket's assignee to their team in agents.csv and count only status `closed` (not
`resolved`, per helpdesk/README.md); print the team with the most.
"""

import csv
from collections import Counter

with open("helpdesk/agents.csv", newline="", encoding="utf-8") as handle:
    team_of = {row["agent_id"]: row["team"] for row in csv.DictReader(handle)}

with open("helpdesk/tickets.csv", newline="", encoding="utf-8") as handle:
    closed = Counter(team_of[row["assignee_id"]] for row in csv.DictReader(handle) if row["status"] == "closed")

(first, first_count), (_, second_count) = closed.most_common(2)
assert first_count > second_count, "the question needs a single winner"
print(first)
