"""The final league table, with the competition's tie-breaking rules."""

from functools import cmp_to_key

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

    def compare(team_a: str, team_b: str) -> int:
        record_a, record_b = overall[team_a], overall[team_b]
        if record_a.points != record_b.points:
            return record_b.points - record_a.points
        mini = tally(matches, among={team_a, team_b})
        mini_a, mini_b = mini[team_a], mini[team_b]
        for value_a, value_b in (
            (mini_a.points, mini_b.points),
            (mini_a.goal_difference, mini_b.goal_difference),
            (mini_a.goals_for, mini_b.goals_for),
            (record_a.goal_difference, record_b.goal_difference),
            (record_a.goals_for, record_b.goals_for),
        ):
            if value_a != value_b:
                return value_b - value_a
        return -1 if team_a < team_b else (1 if team_a > team_b else 0)

    order = sorted(overall, key=cmp_to_key(compare))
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
