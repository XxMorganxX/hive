"""Postage quotes for the shop's parcels, from the courier's published rate card.

Rate card (domestic prices, in cents). A parcel belongs to the first band whose
limit it does not exceed, so a band covers weights up to and including its limit:

    up to and including   100 g      95
    up to and including   250 g     160
    up to and including   500 g     245
    up to and including  1000 g     390
    up to and including  2000 g     610

Above 2000 g, the 2000 g price applies plus 180 cents for every started 500 g over
2000 g (2001 g to 2500 g adds one step, 2501 g to 3000 g adds two, and so on).
Parcels over 20000 g are not accepted.

Zones scale the domestic price: "domestic" 100%, "europe" 180%, "world" 260%,
rounded to the nearest cent with halves rounded up.
"""

BANDS = [(100, 95), (250, 160), (500, 245), (1000, 390), (2000, 610)]
HEAVY_STEP_GRAMS = 500
HEAVY_STEP_CENTS = 180
MAX_WEIGHT_GRAMS = 20_000
ZONE_PERCENT = {"domestic": 100, "europe": 180, "world": 260}


def _domestic_cents(weight_grams: int) -> int:
    for limit, cents in BANDS:
        if weight_grams <= limit:
            return cents
    heaviest_limit, heaviest_cents = BANDS[-1]
    over = weight_grams - heaviest_limit
    started_steps = -(-over // HEAVY_STEP_GRAMS)
    return heaviest_cents + started_steps * HEAVY_STEP_CENTS


def quote(weight_grams: int, zone: str = "domestic") -> dict:
    """Quote postage for one parcel.

    weight_grams is a whole number of grams, from 1 to MAX_WEIGHT_GRAMS.
    Returns {"zone": zone, "cents": price in cents}.
    """
    if zone not in ZONE_PERCENT:
        raise ValueError(f"unknown zone: {zone!r}")
    if not 1 <= weight_grams <= MAX_WEIGHT_GRAMS:
        raise ValueError(f"weight must be 1 to {MAX_WEIGHT_GRAMS} g, got {weight_grams}")
    domestic = _domestic_cents(weight_grams)
    cents = (domestic * ZONE_PERCENT[zone] + 50) // 100
    return {"zone": zone, "cents": cents}
