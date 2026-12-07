"""Reference answer for league_group_leader: run with the task's files/ tree as the working directory.

Group B's teams come from teams.json. Per notes/competition-rules.md, void matches are skipped and a
forfeit is a 3-0 win for the opponent; the points deduction comes from notes/disciplinary-bulletin.md;
teams are ranked by points, then goal difference, then goals scored.
"""

import csv
import json
import re
from pathlib import Path

GROUP = "B"
WIN_POINTS, DRAW_POINTS = 3, 1
FORFEIT_SCORE = 3

teams = {team["id"]: team["name"] for team in json.loads(Path("teams.json").read_text(encoding="utf-8"))["teams"] if team["group"] == GROUP}
points = dict.fromkeys(teams, 0)
goals_for = dict.fromkeys(teams, 0)
goals_against = dict.fromkeys(teams, 0)

with open("results/matches.csv", newline="", encoding="utf-8") as handle:
    for row in csv.DictReader(handle):
        home, away = row["home_id"], row["away_id"]
        if home not in teams or row["status"] == "void":
            continue
        if row["status"] == "forfeit":
            home_goals, away_goals = (0, FORFEIT_SCORE) if row["forfeited_by"] == home else (FORFEIT_SCORE, 0)
        else:
            home_goals, away_goals = int(row["home_goals"]), int(row["away_goals"])
        goals_for[home] += home_goals
        goals_against[home] += away_goals
        goals_for[away] += away_goals
        goals_against[away] += home_goals
        if home_goals > away_goals:
            points[home] += WIN_POINTS
        elif home_goals < away_goals:
            points[away] += WIN_POINTS
        else:
            points[home] += DRAW_POINTS
            points[away] += DRAW_POINTS

bulletin = Path("notes/disciplinary-bulletin.md").read_text(encoding="utf-8")
for team_id, deducted in re.findall(r"\(`(T\d+)`\) have (\d+) points deducted", bulletin):
    if team_id in points:
        points[team_id] -= int(deducted)

ranking = sorted(teams, key=lambda team: (points[team], goals_for[team] - goals_against[team], goals_for[team]), reverse=True)
print(teams[ranking[0]])
