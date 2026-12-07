"""Per-team records built from match results."""

from dataclasses import dataclass

POINTS_FOR_WIN = 3
POINTS_FOR_DRAW = 1


@dataclass
class Record:
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    goals_for: int = 0
    goals_against: int = 0

    @property
    def points(self) -> int:
        return POINTS_FOR_WIN * self.won + POINTS_FOR_DRAW * self.drawn

    @property
    def goal_difference(self) -> int:
        return self.goals_for - self.goals_against

    def add(self, scored: int, conceded: int) -> None:
        self.played += 1
        self.goals_for += scored
        self.goals_against += conceded
        if scored > conceded:
            self.won += 1
        elif scored == conceded:
            self.drawn += 1
        else:
            self.lost += 1


def parse_match(result: list) -> tuple[str, str, int, int]:
    """(home, away, home goals, away goals) from [home, away, home goals, away goals]."""
    home, away, home_goals, away_goals = result
    if home == away:
        raise ValueError(f"a team cannot play itself: {home!r}")
    for goals in (home_goals, away_goals):
        if not isinstance(goals, int) or isinstance(goals, bool) or goals < 0:
            raise ValueError(f"goals must be a non-negative int, got {goals!r}")
    return home, away, home_goals, away_goals


def tally(matches: list[tuple[str, str, int, int]], among: set[str] | None = None) -> dict[str, Record]:
    """A Record per team from `matches`.

    With `among`, only matches in which both teams are in `among` count, and every team in
    `among` gets a Record even if it played none of those matches. Without it, every team that
    appears in `matches` gets one.
    """
    records = {team: Record() for team in among} if among is not None else {}
    for home, away, home_goals, away_goals in matches:
        if among is not None and not (home in among and away in among):
            continue
        records.setdefault(home, Record()).add(home_goals, away_goals)
        records.setdefault(away, Record()).add(away_goals, home_goals)
    return records
