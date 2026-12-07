"""The final league table, with the competition's tie-breaking rules."""

from records import parse_match, tally


def final_table(results: list[list]) -> list[dict]:
    """The league table after all `results`, top team first.

    `results` is a list of [home team, away team, home goals, away goals]. A win is worth 3
    points and a draw 1. Teams are ranked by points. Teams that finish level on points are
    separated by these criteria, in order:

      1. points won in the matches played among the teams level on points,
      2. goal difference in those matches,
      3. goals scored in those matches,
      4. goal difference over all matches,
      5. goals scored over all matches,
      6. team name, A to Z.

    Criteria 1-3 form a mini-table of only the matches between the teams in the tied group.
    When three or more teams are level, the mini-table covers all of them at once. If the
    mini-table separates some of the teams but leaves two or more of them level on all of
    criteria 1-3, each such set of still-level teams gets a new mini-table of only the matches
    among its own teams, criteria 1-3 are applied to that, and so on. Criteria 4-6 decide only
    between teams that no mini-table can separate.

    Each row is {"position": 1, 2, ..., "team", "played", "won", "drawn", "lost",
    "goals_for", "goals_against", "goal_difference", "points"}.
    """
    matches = [parse_match(result) for result in results]
    overall = tally(matches)

    def overall_key(team: str) -> tuple:
        record = overall[team]
        return (-record.goal_difference, -record.goals_for, team)

    def rank_level_teams(teams: list[str]) -> list[str]:
        """`teams`, all level so far, in order: mini-table first, then the overall criteria."""
        if len(teams) == 1:
            return teams
        mini = tally(matches, among=set(teams))
        levels: dict[tuple, list[str]] = {}
        for team in teams:
            record = mini[team]
            levels.setdefault((-record.points, -record.goal_difference, -record.goals_for), []).append(team)
        if len(levels) == 1:
            # No mini-table can separate them: only the overall criteria are left.
            return sorted(teams, key=overall_key)
        # Each set still level gets a mini-table of its own matches, which may separate it.
        return [team for level in sorted(levels) for team in rank_level_teams(levels[level])]

    on_points: dict[int, list[str]] = {}
    for team, record in overall.items():
        on_points.setdefault(record.points, []).append(team)
    order = [team for points in sorted(on_points, reverse=True) for team in rank_level_teams(on_points[points])]
    return [_row(position, team, overall[team]) for position, team in enumerate(order, start=1)]


def _row(position: int, team: str, record) -> dict:
    return {
        "position": position,
        "team": team,
        "played": record.played,
        "won": record.won,
        "drawn": record.drawn,
        "lost": record.lost,
        "goals_for": record.goals_for,
        "goals_against": record.goals_against,
        "goal_difference": record.goal_difference,
        "points": record.points,
    }
