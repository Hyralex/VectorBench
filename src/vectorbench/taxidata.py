"""Read LocalTC's MSFS airport cache into north-up taxi diagrams. Never write the cache."""

from dataclasses import dataclass, field
import json
import logging
import math
import os
from pathlib import Path

from .airport import KPAE, PATHS, TAXI_NAMES


# LocalTC's LocalFrame uses this scale. Screen coordinates increase to the south.
METRES_PER_DEGREE = 111_320.
SERVICES = ("Other", "ATIS", "Multicom", "Unicom", "CTAF", "Ground", "Tower",
            "Clearance", "Approach", "Departure", "Center", "FSS", "AWOS", "ASOS",
            "Clearance pretaxi", "Remote clearance")
KINDS = {name.lower().replace(" ", "_"): i for i, name in enumerate(SERVICES)}
Point = tuple[float, float]


@dataclass
class Layout:
    icao: str
    name: str
    lat: float
    lon: float
    elevation: float
    magvar: float
    frequencies: tuple[tuple[int, float, str], ...]
    region: str = ""
    synthetic: bool = False
    edges: list[tuple[Point, Point, float, bool, str]] = field(default_factory=list)
    stands: list[tuple[float, float, str]] = field(default_factory=list)
    runways: list[tuple[Point, Point, float, str, str]] = field(default_factory=list)
    stops: list[Point] = field(default_factory=list)

    @property
    def _longitude_scale(self):
        return METRES_PER_DEGREE * math.cos(math.radians(self.lat))

    def xy(self, lat, lon) -> Point:
        east = ((lon - self.lon + 180) % 360 - 180) * self._longitude_scale
        return east, (self.lat - lat) * METRES_PER_DEGREE

    def coordinates(self, x, y) -> Point:
        lon = self.lon + x / self._longitude_scale
        return self.lat - y / METRES_PER_DEGREE, (lon + 180) % 360 - 180

    def on_runway(self, lat, lon) -> bool:
        x, y = self.xy(lat, lon)
        for (x1, y1), (x2, y2), width, _, _ in self.runways:
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy)
            along = ((x - x1) * dx + (y - y1) * dy) / length
            across = ((x - x1) * dy - (y - y1) * dx) / length
            if -1e-6 <= along <= length + 1e-6 and abs(across) <= width / 2 + 1e-6:
                return True
        return False


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite number")
    return float(value)


def _text(value):
    if not isinstance(value, str):
        raise ValueError("Expected a label")
    return value.strip()


def _position(row):
    lat, lon = _number(row["lat"]), _number(row["lon"])
    if not (-90 < lat < 90 and -180 <= lon <= 180):
        raise ValueError("Invalid airport coordinates")
    return lat, lon


def _ident(end):
    number = end["number"]
    return (f"{number:02d}" if number else "") + end.get("designator", "")


def _layout(data):
    icao = data["icao"].upper()
    if not icao.isascii() or not icao.isalnum() or len(icao) > 5:
        raise ValueError("Invalid airport identifier")
    variation = _number(data.get("magvar", 0))
    if abs(variation) > 180:  # Legacy caches used west-positive angles in 0–360.
        variation = round(180 - (variation + 180) % 360, 1)
    frequencies = []
    for row in data.get("frequencies", []):
        kind = KINDS.get(row["kind"], 0)
        mhz = _number(row["mhz"])
        if 118 <= mhz <= 136.975:
            frequencies.append((kind, mhz, SERVICES[kind]))
    elevation = _number(data["elev_ft"])
    if not -1500 <= elevation <= 15000:
        raise ValueError("Field elevation outside aircraft limits")
    layout = Layout(icao, _text(data.get("name") or icao), *_position(data), elevation,
                    variation, tuple(frequencies), _text(data.get("region", "")))
    points = {}
    for point in data.get("taxi_points", []):
        xy = layout.xy(*_position(point))
        points[point["index"]] = xy
        if "hold_short" in point["kind"]:
            layout.stops.append(xy)
    parking = {}
    for stand in data.get("parking", []):
        if stand.get("kind") == "vehicle":
            continue
        xy = layout.xy(*_position(stand))
        parking[stand["index"]] = xy
        layout.stands.append((*xy, _text(stand.get("name") or f"Stand {stand['index']}")))
    for path in data.get("taxi_paths", []):
        if path["kind"] not in ("taxi", "path", "parking"):
            continue
        is_parking = path["kind"] == "parking"
        start = points.get(path["start"])
        end = (parking if is_parking else points).get(path["end"])
        if start is None or end is None or start == end:
            continue
        width = _number(path.get("width_m", 0))
        layout.edges.append((start, end, width if width > 0 else 10., is_parking, _text(path.get("name", ""))))
    for runway in data.get("runways", []):
        x, y = layout.xy(*_position(runway))
        half = _number(runway["length_m"]) / 2
        width = _number(runway["width_m"])
        if half < 0.5 or width <= 0:
            continue
        heading = math.radians(_number(runway["heading_true"]))
        dx, dy = half * math.sin(heading), -half * math.cos(heading)
        layout.runways.append(((x - dx, y - dy), (x + dx, y + dy), width,
                               _ident(runway["primary"]), _ident(runway["secondary"])))
    return layout


def _fallback():
    pack = KPAE
    layout = Layout(pack.icao, "KPAE - SYNTHETIC TRAINING", pack.lat, pack.lon, pack.elevation,
                    0., pack.frequencies, pack.region, synthetic=True)

    def point(along, right):
        east, north = pack.offset(along, right)
        return east, -north

    points = [point(a, r) for a, r, _ in pack.points]
    parking = point(*pack.parking)
    layout.stands.append((*parking, "PARKING 1"))
    layout.stops = [xy for xy, (_, _, kind) in zip(points, pack.points) if kind == 2]
    for kind, start, end, name in PATHS:
        if kind != 2:
            dest = parking if kind == 3 else points[end]
            layout.edges.append((points[start], dest, 20., kind == 3, TAXI_NAMES[name]))
    layout.runways.append((point(-pack.threshold, 0), point(pack.threshold, 0),
                           pack.width, pack.reciprocal, pack.runway))
    return layout


def _directory():
    if os.name == "nt":
        root = Path.home() / "AppData" / "Local"
        cache = Path(os.environ.get("LOCALAPPDATA") or root) / "LocalTC" / "airports"
        return cache if cache.is_dir() else root / "LocalTC" / "airports"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "localtc" / "airports"


def catalog(directory=None) -> dict[str, Layout]:
    """Index airports with usable aircraft taxi paths, ignoring broken or incomplete cache files."""
    folder = Path(directory) if directory is not None else _directory()
    result = {}
    for path in sorted(folder.glob("*.json")):
        try:
            layout = _layout(json.loads(path.read_bytes()))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
            logging.getLogger(__name__).debug("Skipping airport %s: %s", path.name, exc)
            continue
        if any(not edge[3] for edge in layout.edges):
            result[layout.icao] = layout
    if "KPAE" not in result:
        result["KPAE"] = _fallback()
    return dict(sorted(result.items()))
