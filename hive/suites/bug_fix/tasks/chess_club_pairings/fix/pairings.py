"""Pairing the next round of the club's Swiss-system tournament."""

from standings import ranked


def _split_pairs(group: list[dict]) -> list[list[str]]:
    """Pair an even-sized list of players, given in ranking order: the first player of the top
    half plays the first player of the bottom half, the second plays the second, and so on.
    With A, B, C, D, E, F that gives A-D, B-E and C-F."""
    half = len(group) // 2
    return [[top["name"], bottom["name"]] for top, bottom in zip(group[:half], group[half:])]


def pair_round(players: list[dict]) -> dict:
    """The pairings for the next round.

    1. Rank the players (standings.ranked).
    2. With an odd number of players, the lowest-ranked player gets the bye and sits the round out.
    3. Players on equal points form a score group. Pair the score groups one at a time, from the
       group with the most points down. A player who floated down from the group above joins this
       group at its top, above all its own members, since a floater has more points than any of
       them. If the group then has an odd number of players, its lowest-ranked player floats
       down to the next group. The rest are paired as _split_pairs describes, in ranking order
       with any floater first.
    Since the bye leaves an even number of players, nobody is left over after the last group.

    Returns {"bye": the name of the player with the bye, or None, "boards": [[name, name], ...]}:
    one board per game, in the order the games were paired, each listing the higher-ranked
    player first.
    """
    order = ranked(players)
    bye = None
    if len(order) % 2:
        bye = order.pop()["name"]
    groups: list[list[dict]] = []
    for player in order:
        if groups and groups[-1][0]["points"] == player["points"]:
            groups[-1].append(player)
        else:
            groups.append([player])
    boards = []
    floater = None
    for group in groups:
        members = ([floater] if floater is not None else []) + group
        floater = members.pop() if len(members) % 2 else None
        boards.extend(_split_pairs(members))
    return {"bye": bye, "boards": boards}
