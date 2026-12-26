"""Synthetic training airports shared by the diagram, protocol and exercises."""

from dataclasses import dataclass
import math
import struct

LAT, LON, ELEVATION = 47.9063, -122.2816, 606.0
METERS_PER_DEGREE = 111120.0
HEADING, LENGTH, WIDTH = 340.0, 2700.0, 45.0
FREQUENCIES = ((1, 128.65, "ATIS"), (5, 121.8, "Ground"), (6, 120.2, "Tower"),
               (7, 127.25, "Clearance"), (8, 124.675, "Approach"), (9, 124.675, "Departure"))
# Shared layout, measured along the approach heading and to its right (metres).
POINTS = ((-1250, 300, 1), (-1250, 150, 1), (-1250, 60, 2), (-1250, 0, 1),
          (0, 150, 1), (0, 60, 2), (0, 0, 1), (1250, 150, 1), (1250, 60, 2), (1250, 0, 1))
PARKING = (-1250, 340)
# Type, start point, end point, taxi name index (parking end refers to parking index).
PATHS = ((3, 0, 0, 0), (1, 0, 1, 0), (1, 1, 2, 1), (1, 2, 3, 1),
         (1, 1, 4, 0), (1, 4, 5, 2), (1, 5, 6, 2), (1, 4, 7, 0),
         (1, 7, 8, 3), (1, 8, 9, 3), (2, 3, 6, 0), (2, 6, 9, 0))
TAXI_NAMES = ("A", "A1", "A2", "A3")


@dataclass(frozen=True)
class AirportPack:
    """Fictional flat-field test layout. Coordinates are map anchors only."""

    icao: str
    region: str
    lat: float
    lon: float
    elevation: float
    heading: float
    length: float
    width: float
    runway: str
    reciprocal: str
    frequencies: tuple = FREQUENCIES

    magvar = 0.

    def on_runway(self, lat, lon):
        along, right = self.local_position(lat, lon)
        return abs(along) <= self.length / 2 + 1e-6 and abs(right) <= self.width / 2 + 1e-6

    @property
    def threshold(self):
        return -self.length / 2

    @property
    def intersections(self):
        return self.threshold + 100, 0., -self.threshold - 100

    @property
    def parking(self):
        return self.intersections[0], PARKING[1]

    @property
    def points(self):
        scale = self.intersections[-1] / 1250
        return tuple((along * scale, right, kind) for along, right, kind in POINTS)

    def frequency(self, service):
        return next(mhz for _, mhz, name in self.frequencies if name == service)

    def offset(self, along, right):
        angle = math.radians(self.heading)
        return (along * math.sin(angle) + right * math.cos(angle),
                along * math.cos(angle) - right * math.sin(angle))

    def coordinates(self, along, right):
        east, north = self.offset(along, right)
        return (self.lat + north / METERS_PER_DEGREE,
                self.lon + east / (METERS_PER_DEGREE * math.cos(math.radians(self.lat))))

    def local_position(self, lat, lon):
        east = (lon - self.lon) * METERS_PER_DEGREE * math.cos(math.radians(self.lat))
        north = (lat - self.lat) * METERS_PER_DEGREE
        angle = math.radians(self.heading)
        return east * math.sin(angle) + north * math.cos(angle), east * math.cos(angle) - north * math.sin(angle)


KPAE = AirportPack("KPAE", "K1", LAT, LON, ELEVATION, HEADING, LENGTH, WIDTH, "34L", "16R")
# NZ fixtures deliberately use synthetic geometry, elevations and test channels.
NZHN = AirportPack("NZHN", "NZ", -37.867, 175.332, 170., 180., 2000., 40., "18", "36",
                   ((1, 128.5, "ATIS"), (5, 121.7, "Ground"), (6, 119.5, "Tower"),
                    (7, 127.5, "Clearance"), (8, 124.5, "Approach"), (9, 124.5, "Departure")))
NZCH = AirportPack("NZCH", "NZ", -43.49, 172.53, 120., 20., 3200., 45., "02", "20",
                   ((1, 128.9, "ATIS"), (5, 121.9, "Ground"), (6, 118.7, "Tower"),
                    (7, 127.1, "Clearance"), (8, 124.1, "Approach"), (9, 124.1, "Departure")))
PACKS = {pack.icao: pack for pack in (KPAE, NZHN, NZCH)}

# Keep the original KPAE helpers for standalone callers.
offset = KPAE.offset
coordinates = KPAE.coordinates
local_position = KPAE.local_position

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


def airport_list(pack=KPAE):
    return struct.pack("<6s3sddd", pack.icao.encode(), pack.region.encode(),
                       pack.lat, pack.lon, pack.elevation * .3048)


def _runway_id(label):
    return int(label[:2]), {"": 0, "L": 1, "R": 2, "C": 3}[label[2:]]


def records(pack=KPAE):
    if getattr(pack, "open_data", False):
        return open_records(pack)
    position = (pack.lat, pack.lon, pack.elevation * .3048)
    end = _runway_id(pack.runway)
    return {
        "AIRPORT": [(*position, 0., f"{pack.icao} - SYNTHETIC TRAINING".encode(),
                     pack.icao.encode(), pack.region.encode())],
        "RUNWAY": [(*position, (pack.heading + 180) % 360, pack.length, pack.width, 304.8, 4,
                    *_runway_id(pack.reciprocal), *end, b"", b"")],
        "FREQUENCY": [(kind, round(mhz * 1e6), f"Synthetic {name}".encode())
                      for kind, mhz, name in pack.frequencies],
        "TAXI_POINT": [(kind, 0, *pack.offset(along, right)) for along, right, kind in pack.points],
        "TAXI_PARKING": [(2, 1, 1, 0, 1, (pack.heading - 90) % 360, 10., *pack.offset(*pack.parking))],
        "TAXI_PATH": [(kind, pack.width if kind == 2 else 20., end[0] if kind == 2 else 0,
                       end[1] if kind == 2 else 0, start, finish, name) for kind, start, finish, name in PATHS],
        "TAXI_NAME": [(name.encode(),) for name in TAXI_NAMES],
    }

def facility_data(request, definition, pack=KPAE):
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
    data = records(pack)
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

def open_records(pack):
    import math
    import re
    rows = {key: [] for key in SCHEMAS}
    rows["AIRPORT"].append((pack.lat,pack.lon,pack.elevation*.3048,-pack.magvar,
                            pack.name.encode(),pack.icao.encode(),pack.region.encode()))
    rows["FREQUENCY"] = [(kind,round(mhz*1e6),name.encode()) for kind,mhz,name in pack.frequencies]
    indices, names = {}, {}
    def index(point):
        if point not in indices:
            indices[point] = len(indices)
            hold = any(math.dist(point,s)<2 for s in pack.stops)
            rows["TAXI_POINT"].append((2 if hold else 1,0,point[0],-point[1]))
        return indices[point]
    for start,end,width,parking,name in pack.edges:
        if name not in names:
            names[name] = len(names)
            rows["TAXI_NAME"].append((name.encode(),))
        a = index(start)
        if parking:
            b = len(rows["TAXI_PARKING"])
            digits = re.search(r"\d+",name)
            rows["TAXI_PARKING"].append((2,1,1,0,int(digits.group()) if digits else b+1,0.,10.,end[0],-end[1]))
        else:
            b = index(end)
        rows["TAXI_PATH"].append((3 if parking else 1,width,0,0,a,b,names[name]))
    for a,b,width,primary,secondary in pack.runways:
        if not all(re.fullmatch(r"\d{1,2}[LRC]?",s) for s in (primary,secondary)):
            continue
        centre = pack.coordinates((a[0]+b[0])/2,(a[1]+b[1])/2)
        heading = math.degrees(math.atan2(b[0]-a[0],a[1]-b[1]))%360
        def ident(s):
            return int(re.match(r"\d+",s).group()), {"L":1,"R":2,"C":3}.get(s[-1],0)
        rows["RUNWAY"].append((*centre,pack.elevation*.3048,heading,math.dist(a,b),width,304.8,4,
                               *ident(primary),*ident(secondary),b"",b""))
    return rows
