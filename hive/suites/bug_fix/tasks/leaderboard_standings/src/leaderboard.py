"""Standings for the weekly puzzle contest leaderboard."""

from datetime import datetime


def _best_entries(entries: list[dict]) -> dict[str, tuple[int, datetime]]:
    """Each player's best score and the moment they first reached it.

    A player may submit many times. Only their highest score counts, and if they reached that
    score more than once, the earliest of those submissions is the one that counts.
    """
    best: dict[str, tuple[int, datetime]] = {}
    for entry in entries:
        player = entry["player"]
        score = int(entry["score"])
        submitted = datetime.fromisoformat(entry["submitted"])
        if player not in best:
            best[player] = (score, submitted)
            continue
        best_score, best_time = best[player]
        if score > best_score or (score == best_score and submitted < best_time):
            best[player] = (score, submitted)
    return best


def standings(entries: list[dict]) -> list[dict]:
    """The leaderboard, best player first.

    `entries` is a list of submissions, each {"player": name, "score": int, "submitted": an
    ISO 8601 timestamp such as "2026-03-14T09:30:00"}.

    Players are ordered by their best score, highest first. Players with the same best score are
    ordered by who reached it first (the earlier submission ranks higher), and players who also
    reached it at the same moment are ordered by name, A to Z.

    Ranks use standard competition ranking: players with the same best score share a rank, and
    the next rank skips the shared places (1, 2, 2, 4). Each row is
    {"rank": int, "player": name, "score": best score}.
    """
    best = _best_entries(entries)
    ordered = sorted(
        best.items(),
        key=lambda item: (item[1][0], item[1][1], item[0]),
        reverse=True,
    )
    rows = []
    previous_score = None
    rank = 0
    for position, (player, (score, _reached)) in enumerate(ordered, start=1):
        if score != previous_score:
            rank = position
            previous_score = score
        rows.append({"rank": rank, "player": player, "score": score})
    return rows
