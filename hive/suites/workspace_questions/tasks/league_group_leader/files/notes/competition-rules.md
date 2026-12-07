# Competition rules (group stage)

## Points

- A win is worth 3 points, a draw 1 point and a loss 0 points.

## Match status

`results/matches.csv` records every fixture with a `status`:

- `played`: the score in `home_goals` and `away_goals` stands.
- `forfeit`: the match was abandoned and the team in `forfeited_by` forfeited it. A forfeited
  match is recorded as a 3-0 win for the opponent, whatever the goal columns show. The goal
  columns hold the score at the moment of abandonment and are not used.
- `void`: the match was annulled and replayed later. The replay has its own row with status
  `played`. A void match counts for nothing: no points and no goals.

## Ranking

Teams in a group are ranked by, in order:

1. points (after any deductions in the disciplinary bulletin);
2. goal difference (goals for minus goals against);
3. goals scored.
