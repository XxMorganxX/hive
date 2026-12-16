def cheapest_radio_cover(org: dict) -> list:
    def rank(option: tuple[int, list[str]]) -> tuple:
        return (option[0], len(option[1]), option[1])

    def join(options: list[tuple[int, list[str]]]) -> tuple[int, list[str]]:
        return sum(cost for cost, _ in options), sorted(name for _, names in options for name in names)

    def solve(name: str, person: dict) -> tuple:
        """Best sets for the subtree in three states: (has a radio, covered by a report, left for the manager)."""
        children = [solve(child, info) for child, info in person["reports"].items()]
        has = join([(person["cost"], [name])] + [min(child, key=rank) for child in children])
        # Not holding a radio: every report must be covered within its own subtree (or hold one).
        own = [min(child[0], child[1], key=rank) for child in children]
        waiting = join(own)
        # Covered by a report: at least one report must hold a radio.
        covered = None
        for i, child in enumerate(children):
            option = join(own[:i] + [child[0]] + own[i + 1:])
            if covered is None or rank(option) < rank(covered):
                covered = option
        if covered is None:
            covered = (float("inf"), [])
        return has, covered, waiting

    (head, info), = org.items()
    has, covered, _ = solve(head, info)
    cost, names = min(has, covered, key=rank)
    return [cost, names]
