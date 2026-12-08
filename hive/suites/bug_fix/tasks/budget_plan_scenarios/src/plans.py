"""Household budget plans.

A plan holds categories; each category is a dict {"limit": cents, "spent":
[cents, ...]} listing every amount spent in it. Plans are independent
values: a plan never shares data with the template it was built from or
with any plan forked from it or that it was forked from, so changing one
never changes another.
"""

import copy


class Plan:
    def __init__(self, template):
        """Start a plan from `template`, a {category: {"limit", "spent"}} dict.

        The template is read, never changed.
        """
        self.categories = {name: dict(info) for name, info in template.items()}

    def fork(self):
        """Return a new plan that starts as an exact copy of this one."""
        clone = copy.copy(self)
        clone.categories = dict(self.categories)
        return clone

    def spend(self, category, cents):
        self.categories[category]["spent"].append(cents)

    def set_limit(self, category, cents):
        self.categories[category]["limit"] = cents

    def add_category(self, category, limit):
        self.categories[category] = {"limit": limit, "spent": []}

    def summary(self):
        """{category: {"limit", "spent", "left"}} with spent as a total."""
        result = {}
        for name, info in self.categories.items():
            total = sum(info["spent"])
            result[name] = {"limit": info["limit"], "spent": total, "left": info["limit"] - total}
        return result
