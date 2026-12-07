from decimal import ROUND_HALF_UP, Decimal, localcontext

# Comfortably above the 30-digit input limit plus 10 places, so quantize never runs out of precision.
WORKING_PRECISION = 80


def round_half_up_decimal(value: str, places: int) -> str:
    with localcontext() as context:
        context.prec = WORKING_PRECISION
        rounded = Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        if rounded == 0:
            rounded = rounded.copy_abs()
        return format(rounded, "f")
