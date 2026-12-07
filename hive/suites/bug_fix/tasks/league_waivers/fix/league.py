"""Off-season roster moves for a small amateur league."""

MAX_ROSTER = 5


class Team:
    """One team's roster during the off-season.

    A team signs players, waives players it no longer wants and trades players with
    other teams. A team may not re-sign a player it waived itself during this
    off-season; every other team is free to sign that player.
    """

    def __init__(self, name: str):
        self.name = name
        self.players: list[str] = []
        self.waived: list[str] = []

    def has_room(self) -> bool:
        return len(self.players) < MAX_ROSTER

    def can_sign(self, player: str) -> bool:
        return self.has_room() and player not in self.players and player not in self.waived

    def sign(self, player: str) -> None:
        self.players.append(player)

    def waive(self, player: str) -> None:
        self.players.remove(player)
        self.waived.append(player)


class League:
    """All teams of the league. A player belongs to at most one team at a time."""

    def __init__(self, team_names: list[str]):
        self.teams = {name: Team(name) for name in team_names}

    def team_of(self, player: str) -> Team | None:
        for team in self.teams.values():
            if player in team.players:
                return team
        return None

    def sign(self, team_name: str, player: str) -> bool:
        team = self.teams.get(team_name)
        if team is None or self.team_of(player) is not None or not team.can_sign(player):
            return False
        team.sign(player)
        return True

    def waive(self, team_name: str, player: str) -> bool:
        team = self.teams.get(team_name)
        if team is None or player not in team.players:
            return False
        team.waive(player)
        return True

    def trade(self, team_a: str, player_a: str, team_b: str, player_b: str) -> bool:
        """Swap player_a (on team_a) for player_b (on team_b). Waivers don't apply to trades."""
        first, second = self.teams.get(team_a), self.teams.get(team_b)
        if first is None or second is None or first is second:
            return False
        if player_a not in first.players or player_b not in second.players:
            return False
        first.players[first.players.index(player_a)] = player_b
        second.players[second.players.index(player_b)] = player_a
        return True


def run_offseason(team_names: list[str], moves: list[list[str]]) -> dict:
    """Apply roster moves in order and report the result.

    Each move is one of:
        ["sign", team, player]
        ["waive", team, player]
        ["trade", team_a, player_a, team_b, player_b]
    A move that breaks a rule (unknown team, a player already on a team, a full roster
    of MAX_ROSTER players, a team re-signing a player it waived, a player not on the
    team) is rejected and changes nothing.

    Returns {"rosters": {team: [players in roster order]},
             "rejected": [indexes of the rejected moves, in order]}.
    A signed player joins the end of the roster; a traded player takes the roster
    place of the player they were traded for.
    """
    league = League(team_names)
    rejected = []
    for index, move in enumerate(moves):
        kind, *details = move
        if kind == "sign":
            accepted = league.sign(*details)
        elif kind == "waive":
            accepted = league.waive(*details)
        elif kind == "trade":
            accepted = league.trade(*details)
        else:
            accepted = False
        if not accepted:
            rejected.append(index)
    return {"rosters": {name: list(team.players) for name, team in league.teams.items()}, "rejected": rejected}
