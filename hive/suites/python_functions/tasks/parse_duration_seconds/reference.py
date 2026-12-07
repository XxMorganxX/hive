import re

UNIT_SECONDS = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_duration_seconds(text: str) -> int:
    return sum(
        int(amount) * UNIT_SECONDS[unit.lower()]
        for amount, unit in re.findall(r"(\d+)([wdhmsWDHMS])", text)
    )
