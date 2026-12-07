"""Resolving the deploy settings of every environment from shared defaults."""

from layering import merge

DATABASE_KEY = "database"


def resolve(defaults: dict, environment: str, layers: list[dict]) -> dict:
    """The settings of one environment: the defaults with each layer laid over them in order.

    The result also records the environment's name under "environment", and each
    environment gets a database of its own: when the settings name a database, that
    name gets "_<environment>" appended.
    """
    settings = merge(defaults, {"environment": environment})
    for layer in layers:
        settings = merge(settings, layer)
    database = settings.get(DATABASE_KEY)
    if isinstance(database, dict) and isinstance(database.get("name"), str):
        database["name"] = f"{database['name']}_{environment}"
    return settings


def resolve_environments(defaults: dict, environments: dict[str, list[dict]]) -> dict[str, dict]:
    """Resolve every environment, in the order given. See `resolve` and `layering.merge`.

    Environments are independent: each one's settings depend only on the defaults and
    that environment's own layers, never on which environments were resolved before it.
    """
    return {name: resolve(defaults, name, layers) for name, layers in environments.items()}
