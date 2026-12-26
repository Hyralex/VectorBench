"""Synthetic aircraft state, flat terrain and elapsed-time motion controls."""

from dataclasses import dataclass, fields
import math
import time

from .airport import PACKS


@dataclass
class Aircraft:
    latitude: float = 47.9
    longitude: float = -122.28
    altitude: float = 2000.0
    field_elevation: float = 600.0
    climb_rate: float = 0.0
    heading: float = 270.0
    speed: float = 110.0
    callsign: str = "N172VB"
    com1: float = 118.3
    com2: float = 121.5
    squawk: str = "1200"
    xpdr_mode: int = 4
    tx_radio: int = 1
    xpdr_ident: bool = False
    gear_down: bool = True
    flaps: int = 0
    engine_running: bool = True
    parking_brake: bool = False

    icao: str = "KPAE"

    @property
    def airport(self):
        return PACKS.get(self.icao)

    def validate(self) -> None:
        if self.airport is None:
            raise ValueError("Unknown airport pack")
        limits = {
            "latitude": (-90, 90), "longitude": (-180, 180),
            "altitude": (-1500, 60000), "field_elevation": (-1500, 15000),
            "heading": (0, 360), "speed": (0, 700), "climb_rate": (-10000, 10000),
            "xpdr_mode": (0, 5), "tx_radio": (1, 2), "com1": (118, 136.975), "com2": (118, 136.975), "flaps": (0, 3),
        }
        for name, (minimum, maximum) in limits.items():
            value = getattr(self, name)
            if not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"{name.replace('_', ' ')} must be between {minimum} and {maximum}")
        if self.altitude < self.field_elevation:
            raise ValueError("Altitude must be at or above field elevation")
        if len(self.squawk) != 4 or any(digit not in "01234567" for digit in self.squawk):
            raise ValueError("Squawk must contain four octal digits (0–7)")
        if not self.callsign.strip() or len(self.callsign) > 15 or not self.callsign.isascii():
            raise ValueError("Callsign must contain 1–15 ASCII characters")

    def apply(self, candidate: "Aircraft") -> None:
        candidate.validate()
        for field in fields(self):
            setattr(self, field.name, getattr(candidate, field.name))

    @classmethod
    def preset(cls, name: str) -> "Aircraft":
        presets = {
            "Parked": dict(altitude=600, speed=0, parking_brake=True, engine_running=False),
            "Climb": dict(altitude=2000, speed=90, climb_rate=600),
            "Cruise": dict(altitude=3500, speed=110),
            "Final": dict(altitude=1600, speed=70, climb_rate=-500, flaps=2),
        }
        return cls(**presets[name])

    def advance(self, seconds: float) -> None:
        if self.altitude <= self.field_elevation and self.parking_brake:
            return
        distance = self.speed * seconds / 3600 / 3440.065
        lat, lon, bearing = map(math.radians, (self.latitude, self.longitude, self.heading))
        new_lat = math.asin(max(-1, min(1, math.sin(lat) * math.cos(distance)
                                       + math.cos(lat) * math.sin(distance) * math.cos(bearing))))
        new_lon = lon + math.atan2(math.sin(bearing) * math.sin(distance) * math.cos(lat),
                                  math.cos(distance) - math.sin(lat) * math.sin(new_lat))
        self.latitude = math.degrees(new_lat)
        self.longitude = (math.degrees(new_lon) + 180) % 360 - 180
        self.altitude = max(self.field_elevation, self.altitude + self.climb_rate * seconds / 60)
        if self.altitude >= 60000 and self.climb_rate > 0:
            self.altitude = 60000
            self.climb_rate = 0
        if self.altitude == self.field_elevation and self.climb_rate < 0:
            self.climb_rate = 0

    def values(self) -> dict[str, float | int | str]:
        agl = self.altitude - self.field_elevation
        pack = self.airport
        on_runway = (agl == 0 and abs(self.field_elevation - pack.elevation) < 1
                     and pack.on_runway(self.latitude, self.longitude))
        com1_kind = next((name for _, mhz, name in pack.frequencies if abs(self.com1 - mhz) < .0001), "")
        if math.hypot((self.latitude-pack.lat)*111320, (self.longitude-pack.lon)*111320*math.cos(math.radians(pack.lat))) > 25 * 1852:
            com1_kind = ""
        return {
            "PLANE LATITUDE": self.latitude,
            "PLANE LONGITUDE": self.longitude,
            "PLANE ALTITUDE": self.altitude,
            "INDICATED ALTITUDE": self.altitude,
            "PLANE ALT ABOVE GROUND": agl,
            "RADIO HEIGHT": agl,
            "GROUND ALTITUDE": self.field_elevation,
            "SIM ON GROUND": int(agl == 0),
            "ON ANY RUNWAY": int(on_runway),
            "VERTICAL SPEED": self.climb_rate,
            "PLANE HEADING DEGREES TRUE": self.heading % 360,
            "PLANE HEADING DEGREES MAGNETIC": (self.heading - pack.magvar) % 360,
            "GROUND VELOCITY": self.speed,
            "AIRSPEED INDICATED": self.speed,
            "TITLE": "VectorBench C172",
            "ATC ID": self.callsign,
            "ATC AIRLINE": "",
            "ATC FLIGHT NUMBER": "",
            "GEAR CENTER POSITION": float(self.gear_down),
            "ATC TYPE": "Cessna",
            "ATC MODEL": "C172",
            "COM ACTIVE FREQUENCY:1": self.com1,
            "COM ACTIVE FREQUENCY:2": self.com2,
            "COM ACTIVE FREQ TYPE:1": com1_kind,
            "COM ACTIVE FREQ IDENT:1": self.icao if com1_kind else "",
            "COM STANDBY FREQUENCY:1": 121.5,
            "COM TRANSMIT:1": int(self.tx_radio == 1),
            "COM TRANSMIT:2": int(self.tx_radio == 2),
            "TRANSPONDER CODE:1": int(self.squawk, 16),
            "TRANSPONDER STATE:1": self.xpdr_mode,
            "TRANSPONDER IDENT:1": int(self.xpdr_ident),
            "GEAR HANDLE POSITION": int(self.gear_down),
            "GEAR TOTAL PCT EXTENDED": 100 if self.gear_down else 0,
            "FLAPS HANDLE INDEX": self.flaps,
            "FLAPS NUM HANDLE POSITIONS": 4,
            "TRAILING EDGE FLAPS LEFT PERCENT": self.flaps / 3 * 100,
            "BRAKE PARKING POSITION": int(self.parking_brake),
            "GENERAL ENG COMBUSTION:1": int(self.engine_running),
            "GENERAL ENG RPM:1": 2100 if self.engine_running else 0,
            "ENG FUEL FLOW PPH:1": 45 if self.engine_running else 0,
            "ELECTRICAL MASTER BATTERY": 1,
            "AMBIENT WIND DIRECTION": 0,
            "AMBIENT WIND VELOCITY": 0,
            "MAGVAR": pack.magvar,
            "KOHLSMAN SETTING HG:1": 29.92,
            "SEA LEVEL PRESSURE": 29.92,
            "AMBIENT VISIBILITY": 16000,
            "AMBIENT TEMPERATURE": 15,
            "TOTAL WEIGHT": 2300,
            "FUEL TOTAL QUANTITY WEIGHT": 200,
            "G FORCE": 1,
        }


class MotionClock:
    def __init__(self, aircraft: Aircraft, clock=time.monotonic, advance=None):
        self.advance = advance or aircraft.advance
        self.aircraft = aircraft
        self.clock = clock
        self.previous = clock()
        self.running = False
        self.rate = 1

    def tick(self) -> None:
        now = self.clock()
        if self.running:
            self.advance((now - self.previous) * self.rate)
        self.previous = now

    def set_running(self, running: bool) -> None:
        self.tick()
        self.running = running

    def set_rate(self, rate: int) -> None:
        self.tick()
        self.rate = rate
