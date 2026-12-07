"""Daily summary of the readings from the county's weather stations."""

from units import to_celsius

DECIMALS = 1


def station_summary(readings: list[tuple[str, float, str]]) -> dict:
    """Per-station statistics for one day of temperature readings, in degrees Celsius.

    `readings` holds (station, value, unit) for each reading, where unit is one the stations log
    in (see units.to_celsius). Every reading is converted to Celsius before anything is computed.

    Returns:
        {
            "stations": {station: {"readings": int, "mean": float, "min": float, "max": float}},
                        in station-name order, each temperature rounded to one decimal place,
            "frost": sorted names of the stations with at least one reading below 0 °C,
        }
    """
    by_station: dict[str, list[float]] = {}
    for station, value, unit in readings:
        by_station.setdefault(station, []).append(to_celsius(value, unit))

    stations = {}
    for name in sorted(by_station):
        temperatures = by_station[name]
        stations[name] = {
            "readings": len(temperatures),
            "mean": round(sum(temperatures) / len(temperatures), DECIMALS),
            "min": round(min(temperatures), DECIMALS),
            "max": round(max(temperatures), DECIMALS),
        }
    frost = sorted(name for name, temperatures in by_station.items() if min(temperatures) < 0)
    return {"stations": stations, "frost": frost}
