"""The club tournament's standings."""


def ranked(players: list[dict]) -> list[dict]:
    """The players in ranking order: most points first, then highest rating, then name A to Z.

    Each player is {"name": "Ada", "rating": 1640, "points": 1.5}. Points go up in steps of half
    a point. Two players never share a name.
    """
    return sorted(players, key=lambda player: (-player["points"], -player["rating"], player["name"]))
