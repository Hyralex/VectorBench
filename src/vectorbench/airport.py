"""Synthetic KPAE training airport shared by the diagram, protocol and exercises."""

import math
import struct

LAT, LON, ELEVATION = 47.9063, -122.2816, 606.0
METERS_PER_DEGREE = 111120.0
HEADING, LENGTH, WIDTH = 340.0, 2700.0, 45.0
FREQUENCIES = ((1, 128.65, "ATIS"), (5, 121.8, "Ground"), (6, 120.2, "Tower"),
               (7, 127.25, "Clearance"), (8, 124.675, "Approach"), (9, 124.675, "Departure"))
# Along runway 34L (north positive), right of runway (east positive).
POINTS = ((-1250, 300, 1), (-1250, 150, 1), (-1250, 60, 2), (-1250, 0, 1),
          (0, 150, 1), (0, 60, 2), (0, 0, 1), (1250, 150, 1), (1250, 60, 2), (1250, 0, 1))
PARKING = (-1250, 340)
# Type, start point, end point, taxi name index (parking end refers to parking index).
PATHS = ((3, 0, 0, 0), (1, 0, 1, 0), (1, 1, 2, 1), (1, 2, 3, 1),
         (1, 1, 4, 0), (1, 4, 5, 2), (1, 5, 6, 2), (1, 4, 7, 0),
         (1, 7, 8, 3), (1, 8, 9, 3), (2, 3, 6, 0), (2, 6, 9, 0))
TAXI_NAMES = ("A", "A1", "A2", "A3")


def offset(along, right):
    angle = math.radians(HEADING)
    return (along * math.sin(angle) + right * math.cos(angle),
            along * math.cos(angle) - right * math.sin(angle))


def coordinates(along, right):
    east, north = offset(along, right)
    return LAT + north / METERS_PER_DEGREE, LON + east / (METERS_PER_DEGREE * math.cos(math.radians(LAT)))


def local_position(lat, lon):
    east = (lon - LON) * METERS_PER_DEGREE * math.cos(math.radians(LAT))
    north = (lat - LAT) * METERS_PER_DEGREE
    angle = math.radians(HEADING)
    return east * math.sin(angle) + north * math.cos(angle), east * math.cos(angle) - north * math.sin(angle)


# Wire field names and formats used by the LocalTC facilities interface.
SCHEMAS = {
    "AIRPORT": (0, "LATITUDE:d LONGITUDE:d ALTITUDE:d MAGVAR:f NAME64:64s ICAO:8s REGION:8s"),
    "RUNWAY": (1, "LATITUDE:d LONGITUDE:d ALTITUDE:d HEADING:f LENGTH:f WIDTH:f PATTERN_ALTITUDE:f SURFACE:i PRIMARY_NUMBER:i PRIMARY_DESIGNATOR:i SECONDARY_NUMBER:i SECONDARY_DESIGNATOR:i PRIMARY_ILS_ICAO:8s SECONDARY_ILS_ICAO:8s"),
    "FREQUENCY": (3, "TYPE:i FREQUENCY:i NAME:64s"),
    "TAXI_POINT": (14, "TYPE:i ORIENTATION:i BIAS_X:f BIAS_Z:f"),
    "TAXI_PARKING": (15, "TYPE:i TAXI_POINT_TYPE:i NAME:i SUFFIX:i NUMBER:I HEADING:f RADIUS:f BIAS_X:f BIAS_Z:f"),
    "TAXI_PATH": (16, "TYPE:i WIDTH:f RUNWAY_NUMBER:i RUNWAY_DESIGNATOR:i START:i END:i NAME_INDEX:I"),
    "TAXI_NAME": (17, "NAME:32s"),
}


def airport_list():
    return struct.pack("<6s3sddd", b"KPAE", b"K1", LAT, LON, ELEVATION * .3048)


def records():
    return {
        "AIRPORT": [(LAT, LON, ELEVATION * .3048, 0., b"KPAE - SYNTHETIC TRAINING", b"KPAE", b"K1")],
        "RUNWAY": [(LAT, LON, ELEVATION * .3048, 160., LENGTH, WIDTH, 304.8, 4, 16, 2, 34, 1, b"", b"")],
        "FREQUENCY": [(kind, round(mhz * 1e6), f"Synthetic {name}".encode()) for kind, mhz, name in FREQUENCIES],
        "TAXI_POINT": [(kind, 0, *offset(along, right)) for along, right, kind in POINTS],
        "TAXI_PARKING": [(2, 1, 1, 0, 1, 250., 10., *offset(*PARKING))],
        "TAXI_PATH": [(kind, WIDTH if kind == 2 else 20., 34 if kind == 2 else 0,
                       1 if kind == 2 else 0, start, end, name) for kind, start, end, name in PATHS],
        "TAXI_NAME": [(name.encode(),) for name in TAXI_NAMES],
    }


def facility_data(request, definition):
    """Yield data messages for the requested field order, then caller sends END."""
    groups = {}
    stack = []
    for line in definition:
        if line.startswith("OPEN "):
            stack.append(line[5:])
            groups.setdefault(stack[-1], [])
        elif line.startswith("CLOSE "):
            if not stack or stack.pop() != line[6:]:
                return
        elif stack:
            groups[stack[-1]].append(line)
    if stack or "AIRPORT" not in groups:
        return
    data = records()
    unique = 1
    for kind, fields in groups.items():
        if kind not in SCHEMAS:
            continue  # No procedures or other children in this synthetic pack.
        type_id, schema = SCHEMAS[kind]
        names, formats = zip(*(item.split(":") for item in schema.split()))
        if any(name not in names for name in fields):
            continue
        indexes = [names.index(name) for name in fields]
        for index, row in enumerate(data[kind]):
            payload = struct.pack("<" + "".join(formats[i] for i in indexes), *(row[i] for i in indexes))
            yield struct.pack("<7I", request, unique, 0 if kind == "AIRPORT" else 1,
                              type_id, int(kind != "AIRPORT"), index, len(data[kind])) + payload
            unique += 1
