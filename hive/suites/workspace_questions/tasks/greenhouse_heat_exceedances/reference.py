"""Reference answer for greenhouse_heat_exceedances: run with the task's files/ tree as the working directory.

The tomato zone and its limit come from notes/zone-limits.md, the zone's sensors from
sensors/sensors.json, and the count from the temperature rows of sensors/readings.csv
that are strictly above the limit.
"""

import csv
import json
import re
from pathlib import Path

limits_text = Path("notes/zone-limits.md").read_text(encoding="utf-8")
zone, limit = next(
    (match.group(1), float(match.group(2)))
    for match in re.finditer(r"^\| (\w) \| (?:\w+) \| ([\d.]+) °C \|$", limits_text, re.MULTILINE)
    if re.search(rf"^\| {match.group(1)} \| tomatoes \|", limits_text, re.MULTILINE)
)

sensors = json.loads(Path("sensors/sensors.json").read_text(encoding="utf-8"))["sensors"]
zone_sensors = {sensor["id"] for sensor in sensors if sensor["zone"] == zone}

with open("sensors/readings.csv", newline="", encoding="utf-8") as handle:
    count = sum(
        1
        for row in csv.DictReader(handle)
        if row["sensor_id"] in zone_sensors and row["metric"] == "temperature_c" and float(row["value"]) > limit
    )
print(count)
