"""Replaying a day at the loans desk."""

from policies import KINDS, OPENING_RULES, reset_rules


def run_desk(actions: list[list]) -> dict:
    """Replay the day's actions in order, starting from the opening rules.

    Actions:
      ["set", kind, rule, value]  set `rule` to `value` (an int) on that kind
      ["clear", kind, rule]       clear that kind's own setting of `rule`
      ["loan", kind]              lend an item of that kind under the rules in force now
    `kind` is a key of policies.KINDS and `rule` one of the names in OPENING_RULES.
    An action naming an unknown kind is skipped.

    Returns {"loans": one {"kind", "loan_days", "renewals", "daily_fine_cents"} per
             loan, in order, with the values in force when it was made,
             "rules": {kind: {rule: value}} for every kind as the day ends,
             "skipped": the number of actions skipped}.
    """
    reset_rules()
    loans, skipped = [], 0
    for action in actions:
        verb, kind_name = action[0], action[1]
        kind = KINDS.get(kind_name)
        if kind is None:
            skipped += 1
        elif verb == "set":
            kind.set_rule(action[2], action[3])
        elif verb == "clear":
            kind.clear_rule(action[2])
        elif verb == "loan":
            loan = {"kind": kind_name}
            loan.update({name: kind.rule(name) for name in OPENING_RULES})
            loans.append(loan)
        else:
            raise ValueError(f"unknown action {verb!r}")
    rules = {name: {rule: kind.rule(rule) for rule in OPENING_RULES} for name, kind in KINDS.items()}
    return {"loans": loans, "rules": rules, "skipped": skipped}
