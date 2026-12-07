"""Scale a recipe to a different number of servings."""

from units import tidy_quantity


def scale_recipe(recipe: dict, servings: int) -> dict:
    """The recipe rewritten for `servings` people.

    `recipe` is {"name": str, "servings": int, "ingredients": [[name, quantity, unit], ...]},
    where the quantities are what the recipe needs for its own number of servings. Every
    quantity is scaled in proportion: a recipe for 4 rewritten for 6 needs one and a half times
    as much of everything, and rewritten for 2 needs half as much. Each scaled quantity is then
    tidied as units.tidy_quantity describes.

    Returns {"name": str, "servings": servings, "ingredients": [[name, quantity, unit], ...]}
    with the ingredients in their original order. Raises ValueError if either number of
    servings is not a positive whole number.
    """
    base = recipe["servings"]
    if not isinstance(base, int) or base < 1:
        raise ValueError(f"recipe servings must be a positive whole number, not {base!r}")
    if not isinstance(servings, int) or servings < 1:
        raise ValueError(f"servings must be a positive whole number, not {servings!r}")
    factor = servings // base
    ingredients = []
    for name, quantity, unit in recipe["ingredients"]:
        scaled, scaled_unit = tidy_quantity(quantity * factor, unit)
        ingredients.append([name, scaled, scaled_unit])
    return {"name": recipe["name"], "servings": servings, "ingredients": ingredients}
