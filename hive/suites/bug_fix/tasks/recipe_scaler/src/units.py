"""Quantities in a recipe: tidying them into the unit a cook would write."""

import math

# A metric quantity this large or larger is written in the bigger unit instead.
LARGER_UNIT = {"g": ("kg", 1000), "ml": ("l", 1000)}
# Ingredients counted in whole items (eggs, lemons); you cannot buy half an egg.
COUNTED_UNIT = "whole"
DECIMAL_PLACES = 2


def tidy_quantity(quantity: float, unit: str) -> tuple[float | int, str]:
    """A quantity and unit as they should be printed on the recipe card.

    - Grams of 1000 or more are written in kilograms, and millilitres of 1000 or more in litres.
    - Counted ingredients (unit "whole") are rounded up to a whole number, returned as an int.
    - Everything else is rounded to two decimal places.
    """
    if unit == COUNTED_UNIT:
        return math.ceil(quantity), unit
    if unit in LARGER_UNIT:
        larger, size = LARGER_UNIT[unit]
        if quantity >= size:
            quantity, unit = quantity / size, larger
    return round(quantity, DECIMAL_PLACES), unit
