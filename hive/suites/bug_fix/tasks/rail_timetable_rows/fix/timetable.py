"""Read one train's row of a printed timetable.

A row is a list of (station, cell) pairs in running order. A cell is:
  "HH:MM"          the train stops; arrival and departure are the same
  "HH:MM/HH:MM"    the train arrives at the first time, departs at the second
  "|"              the train passes the station without stopping
  ""               the train does not run via that station
Stations with "|" or "" cells are left out of the result.

Times are minutes from the start of the train's service day. Printers do
not always use the GTFS style (see times.py) after midnight, so a row may
go from "23:52" to "00:07". Read the row's times in order (each arrival,
then its departure); whenever a time is earlier than the time read just
before it, midnight has passed, and that time and every later time in the
row are a day (1440 minutes) later than printed. This can happen more than
once in a row. A time equal to the one before it is not earlier.
"""

from times import parse_clock


def read_row(row):
    """Return {"stops": [[station, arrival, departure], ...], "minutes": n}.

    "minutes" is the last stop's arrival minus the first stop's departure,
    and 0 when fewer than two stops remain.
    """
    stops = []
    offset = 0
    previous = None
    for station, cell in row:
        cell = cell.strip()
        if cell in ("", "|"):
            continue
        if "/" in cell:
            arrival_text, departure_text = cell.split("/")
        else:
            arrival_text = departure_text = cell
        times = []
        for text in (arrival_text, departure_text):
            value = parse_clock(text) + offset
            if previous is not None and value < previous:
                offset += 1440
                value += 1440
            times.append(value)
            previous = value
        arrival, departure = times
        stops.append([station, arrival, departure])
    minutes = stops[-1][1] - stops[0][2] if len(stops) >= 2 else 0
    return {"stops": stops, "minutes": minutes}
