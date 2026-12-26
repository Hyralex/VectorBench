"""SimBrief dispatch import. Preserve unresolved legs as explicit gaps."""

from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True, slots=True)
class Fix:
    ident: str
    latitude: float | None
    longitude: float | None
    altitude: float | None = None
    seconds: float | None = None

    @property
    def valid(self):
        return self.latitude is not None and self.longitude is not None


@dataclass(frozen=True, slots=True)
class FlightPlan:
    origin: str
    destination: str
    points: tuple[Fix, ...]
    route: str = ""
    callsign: str = ""
    cruise_ft: float | None = None
    departure_runway: str = ""
    arrival_runway: str = ""


def _text(value):
    if value is None or value == {}:
        return ""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ValueError("Unexpected SimBrief field format.")
    text = " ".join(str(value).split()).upper()
    if not text.isprintable() and text:
        raise ValueError("Invalid characters in SimBrief dispatch.")
    return text


def _number(value, low, high, field):
    if value in ("", None, {}):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"Invalid {field}.") from None
    if isinstance(value, bool) or not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"Invalid {field}.")
    return number


def _fix(row, ident):
    lat = _number(row.get("pos_lat"), -90, 90, f"latitude at {ident}")
    lon = _number(row.get("pos_long"), -180, 180, f"longitude at {ident}")
    altitude = _number(row.get("altitude_feet"), -2000, 100000, f"altitude at {ident}")
    seconds = _number(row.get("time_total"), 0, 604800, f"time at {ident}")
    return Fix(ident, lat, lon, altitude, seconds)


def parse_simbrief(data, airports=None):
    """Use the dispatch navlog as the source of track geometry."""
    if not isinstance(data, dict):
        raise ValueError("Expected a SimBrief JSON dispatch.")
    def section(name):
        value = data.get(name, {})
        if not isinstance(value, dict):
            raise ValueError(f"Invalid SimBrief {name} section.")
        return value

    status = _text(section("fetch").get("status"))
    if status and status != "SUCCESS":
        raise ValueError(f"SimBrief · {status[:160]}")
    general = section("general")
    route = _text(general.get("route"))
    rows = section("navlog").get("fix", [])
    if isinstance(rows, dict):
        rows = [rows] if rows else []
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("Invalid or oversized SimBrief navlog.")
    fixes = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Expected a waypoint in the SimBrief navlog.")
        ident = _text(row.get("ident")) or "UNNAMED"
        if (ident in {"DISCONTINUITY", "DISCO", "GAP", "VECTORS", "MANUAL"}
                or _text(row.get("type")) in {"DISCONTINUITY", "VECTORS"}):
            fixes.append(Fix(ident, None, None))
        else:
            fixes.append(_fix(row, ident))

    def endpoint(name, index):
        airport = section(name)
        code = _text(airport.get("icao_code"))
        if not code.isalnum() or not 3 <= len(code) <= 5:
            raise ValueError(f"Missing or invalid {name} airport code.")
        point = _fix(airport, code)
        if fixes and fixes[index].ident == code:
            logged = fixes.pop(index)
            if logged.valid:
                point = logged
        if airports and code in airports:
            _, lat, lon, elevation, *_ = airports[code]
            if not point.valid:
                point = replace(point, latitude=lat, longitude=lon)
            if point.altitude is None:
                point = replace(point, altitude=elevation)
        if not point.valid:
            raise ValueError(f"Missing coordinates for {code}. Check the dispatch.")
        return point, _text(airport.get("plan_rwy"))

    origin, departure = endpoint("origin", 0)
    destination, arrival = endpoint("destination", -1)
    if origin.seconds is None:
        origin = replace(origin, seconds=0)
    if not fixes and route not in ("DCT", "DIRECT"):
        if not route:
            raise ValueError("Missing navlog and route. Import a complete SimBrief dispatch.")
        fixes.append(Fix("UNRESOLVED ROUTE", None, None))
    callsign = _text(section("atc").get("callsign"))
    if not callsign:
        callsign = _text(general.get("icao_airline")) + _text(general.get("flight_number"))
    cruise = _number(general.get("initial_altitude"), -2000, 100000, "cruise altitude")
    return FlightPlan(origin.ident, destination.ident, (origin, *fixes, destination),
                      route, callsign, cruise, departure, arrival)


def _read(stream, airports):
    limit = 16 * 1024 * 1024
    body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Dispatch exceeds 16 MB.")
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("Open a valid SimBrief JSON dispatch.") from None
    return parse_simbrief(data, airports)


def load_simbrief(path, airports=None):
    with Path(path).open("rb") as stream:
        return _read(stream, airports)


def fetch_simbrief(user, airports=None):
    user = user.strip()
    if not user:
        raise ValueError("Enter your SimBrief username or pilot ID.")
    query = urlencode({"userid" if user.isdigit() else "username": user, "json": 1})
    url = "https://www.simbrief.com/api/xml.fetcher.php?" + query
    try:
        with urlopen(Request(url, headers={"User-Agent": "VectorBench"}), timeout=15) as stream:
            return _read(stream, airports)
    except HTTPError as error:
        error.close()
        if error.code in (400, 403, 404):
            raise ValueError("Check the pilot ID and generate a dispatch on SimBrief.") from None
        raise ValueError(f"SimBrief returned HTTP {error.code}. Try again later.") from None
    except OSError:
        raise ValueError("Cannot reach SimBrief. Check your connection or open a JSON file.") from None
