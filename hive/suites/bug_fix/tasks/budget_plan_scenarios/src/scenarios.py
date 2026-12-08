"""Replay a what-if session against a budget template."""

from plans import Plan


def simulate(template, operations):
    """Run `operations` and report every plan.

    Operations are lists:
      ["new", name]                      a plan built from the template
      ["fork", name, source]             a copy of plan `source` as it is now
      ["spend", plan, category, cents]
      ["limit", plan, category, cents]   set a category's limit
      ["add", plan, category, limit]     a new, empty category
    Names are unique and operations refer only to existing plans and
    categories.

    Returns {"plans": {name: plan summary}, "template": template}, the
    template as it stands after the run (which must be unchanged).
    """
    plans = {}
    for operation in operations:
        kind = operation[0]
        if kind == "new":
            plans[operation[1]] = Plan(template)
        elif kind == "fork":
            plans[operation[1]] = plans[operation[2]].fork()
        elif kind == "spend":
            plans[operation[1]].spend(operation[2], operation[3])
        elif kind == "limit":
            plans[operation[1]].set_limit(operation[2], operation[3])
        elif kind == "add":
            plans[operation[1]].add_category(operation[2], operation[3])
        else:
            raise ValueError(f"unknown operation: {kind}")
    return {"plans": {name: plan.summary() for name, plan in plans.items()}, "template": template}
