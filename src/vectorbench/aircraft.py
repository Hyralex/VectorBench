"""Synthetic aircraft values for the connectivity prototype."""

from dataclasses import dataclass


@dataclass
class Aircraft:
    latitude: float = 47.9
    longitude: float = -122.28
    altitude: float = 2000.0
    field_elevation: float = 600.0
    climb_rate: float = 0.0

    def advance(self, seconds: float) -> None:
        self.altitude = max(self.field_elevation, self.altitude + self.climb_rate * seconds / 60)

    def values(self) -> dict[str, float | int | str]:
        agl = self.altitude - self.field_elevation
        return {
            "PLANE LATITUDE": self.latitude,
            "PLANE LONGITUDE": self.longitude,
            "PLANE ALTITUDE": self.altitude,
            "INDICATED ALTITUDE": self.altitude,
            "PLANE ALT ABOVE GROUND": agl,
            "RADIO HEIGHT": agl,
            "GROUND ALTITUDE": self.field_elevation,
            "SIM ON GROUND": int(agl == 0),
            "VERTICAL SPEED": self.climb_rate,
            "PLANE HEADING DEGREES TRUE": 270,
            "PLANE HEADING DEGREES MAGNETIC": 270,
            "TITLE": "VectorBench C172",
            "ATC ID": "N172VB",
            "ATC TYPE": "Cessna",
            "ATC MODEL": "C172",
            "COM ACTIVE FREQUENCY:1": 118.3,
            "COM ACTIVE FREQUENCY:2": 121.5,
            "COM STANDBY FREQUENCY:1": 121.5,
            "COM TRANSMIT:1": 1,
            "TRANSPONDER CODE:1": 0x1200,
            "TRANSPONDER STATE:1": 4,
            "GEAR HANDLE POSITION": 1,
            "GEAR TOTAL PCT EXTENDED": 100,
            "GENERAL ENG COMBUSTION:1": 1,
            "GENERAL ENG RPM:1": 2100,
            "KOHLSMAN SETTING HG:1": 29.92,
            "SEA LEVEL PRESSURE": 29.92,
            "AMBIENT VISIBILITY": 16000,
            "AMBIENT TEMPERATURE": 15,
            "TOTAL WEIGHT": 2300,
            "FUEL TOTAL QUANTITY WEIGHT": 200,
            "G FORCE": 1,
        }
