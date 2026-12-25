"""Repeatable synthetic airport manoeuvres on a real-time exercise clock."""

from dataclasses import dataclass, replace

from .aircraft import Aircraft
from .airport import ELEVATION, HEADING, LENGTH, PARKING, coordinates


@dataclass(frozen=True)
class Waypoint:
    seconds: float
    along: float
    right: float
    agl: float
    speed: float
    heading: float
    vertical_speed: float
    brake: bool = False


@dataclass(frozen=True)
class Exercise:
    name: str
    frequency: float
    expected: tuple[str, ...]
    waypoints: tuple[Waypoint, ...]
    flaps: int = 0

    def state(self, elapsed: float) -> Aircraft:
        points = self.waypoints
        before = points[0]
        for after in points[1:]:
            if elapsed < after.seconds:
                fraction = max(0., (elapsed - before.seconds) / (after.seconds - before.seconds))
                lat, lon = coordinates(before.along + fraction * (after.along - before.along),
                                       before.right + fraction * (after.right - before.right))
                altitude = ELEVATION + before.agl + fraction * (after.agl - before.agl)
                return Aircraft(latitude=lat, longitude=lon, altitude=altitude, field_elevation=ELEVATION,
                                speed=before.speed, heading=before.heading, climb_rate=before.vertical_speed,
                                parking_brake=before.brake, com1=self.frequency, flaps=self.flaps)
            before = after
        lat, lon = coordinates(before.along, before.right)
        return Aircraft(latitude=lat, longitude=lon, altitude=ELEVATION + before.agl, field_elevation=ELEVATION,
                        speed=before.speed, heading=before.heading, climb_rate=before.vertical_speed,
                        parking_brake=before.brake, com1=self.frequency, flaps=self.flaps)


TAXI = Exercise("Parked to hold short", 121.8, ("PARKED", "TAXI_OUT", "RUNWAY_HOLD"), (
    Waypoint(0, *PARKING, 0, 0, 250, 0, True),
    Waypoint(5, *PARKING, 0, 10, 250, 0),
    Waypoint(59.4, -1250, 60, 0, 0, 250, 0, True),
    Waypoint(70, -1250, 60, 0, 0, 250, 0, True),
))

THRESHOLD = -LENGTH / 2
FINAL_START = THRESHOLD - 5 * 1852
SPEED = 75
DESCENT = 400
FINAL_TIME = 240
FINAL = Exercise("Five-mile final to landing", 120.2, ("APPROACH", "LANDING", "TAXI_IN"), (
    Waypoint(0, FINAL_START, 0, 1600, SPEED, HEADING, -DESCENT),
    Waypoint(FINAL_TIME, THRESHOLD, 0, 0, 65, HEADING, 0),
    Waypoint(FINAL_TIME + 12, THRESHOLD + 400, 0, 0, 15, HEADING, 0),
    Waypoint(FINAL_TIME + 22, THRESHOLD + 477, 0, 0, 0, HEADING, 0, True),
    Waypoint(FINAL_TIME + 30, THRESHOLD + 477, 0, 0, 0, HEADING, 0, True),
), flaps=2)
GO_TIME = 210
GO_ALONG = FINAL_START + (THRESHOLD - FINAL_START) * GO_TIME / FINAL_TIME
GO_AGL = 1600 - DESCENT * GO_TIME / 60
GO_AROUND = Exercise("Go-around", 120.2, ("APPROACH", "LANDING", "DEPARTURE"), (
    FINAL.waypoints[0],
    Waypoint(GO_TIME, GO_ALONG, 0, GO_AGL, 90, HEADING, 1200),
    Waypoint(GO_TIME + 25, GO_ALONG + 1157.5, 0, GO_AGL + 500, 90, HEADING, 1200),
), flaps=2)
EXERCISES = {exercise.name: exercise for exercise in (TAXI, FINAL, GO_AROUND)}


class ExerciseClock:
    def __init__(self, exercise: Exercise, aircraft: Aircraft):
        self.exercise = exercise
        self.aircraft = aircraft
        self.elapsed = 0.
        self.running = False
        self.reset()

    @property
    def complete(self):
        return self.elapsed >= self.exercise.waypoints[-1].seconds

    def reset(self):
        self.elapsed = 0.
        self.running = False
        self.aircraft.apply(self.exercise.state(0))

    def advance(self, seconds):
        if not self.running:
            return
        self.elapsed = min(self.elapsed + seconds, self.exercise.waypoints[-1].seconds)
        state = self.exercise.state(self.elapsed)
        self.aircraft.apply(replace(self.aircraft, latitude=state.latitude, longitude=state.longitude,
                                    altitude=state.altitude, field_elevation=state.field_elevation,
                                    speed=state.speed, heading=state.heading, climb_rate=state.climb_rate,
                                    parking_brake=state.parking_brake))
        if self.complete:
            self.running = False
