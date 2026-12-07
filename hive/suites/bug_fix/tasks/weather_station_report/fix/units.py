"""Converting temperature readings to degrees Celsius."""

KELVIN_AT_ZERO_CELSIUS = 273.15
FAHRENHEIT_AT_ZERO_CELSIUS = 32
CELSIUS_PER_FAHRENHEIT = 5 / 9


def to_celsius(value: float, unit: str) -> float:
    """`value`, a temperature in `unit`, converted to degrees Celsius.

    `unit` is "C", "F" or "K", in either case and with surrounding spaces ignored. The standard
    conversions are used: Celsius = (Fahrenheit - 32) * 5 / 9 and Celsius = kelvin - 273.15.
    Any other unit raises ValueError.
    """
    unit = unit.strip().upper()
    if unit == "C":
        return value
    if unit == "F":
        return (value - FAHRENHEIT_AT_ZERO_CELSIUS) * CELSIUS_PER_FAHRENHEIT
    if unit == "K":
        return value - KELVIN_AT_ZERO_CELSIUS
    raise ValueError(f"unknown temperature unit {unit!r}")
