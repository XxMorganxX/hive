"""Install plans for the build machines."""

from graph import dependency_order


def install_plan(requirements: dict[str, list[str]], installed: list[str] = ()) -> list[str]:
    """The order in which to install a project's packages.

    `requirements` maps each package to the packages it depends on. A dependency that is not a
    key itself is a package with no dependencies of its own, and is installed too. Packages in
    `installed` are already on the machine: they are left out of the plan, and their own
    dependencies are taken as satisfied.

    Each package comes after everything it depends on, and among the packages that could go
    next, the alphabetically first one does (see graph.dependency_order). A dependency cycle
    raises ValueError.
    """
    already = set(installed)
    graph: dict[str, set[str]] = {}
    for package, needs in requirements.items():
        if package in already:
            continue
        graph.setdefault(package, set()).update(need for need in needs if need not in already)
        for need in needs:
            if need not in already:
                graph.setdefault(need, set())
    return dependency_order(graph)
