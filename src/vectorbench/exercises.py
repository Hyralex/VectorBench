"""Deterministic synthetic airport manoeuvres and scripted ground interventions."""

from dataclasses import dataclass, replace
import math

from .aircraft import Aircraft
from .airport import KPAE, PACKS

NM = 1852.
FINAL_TIME = 240.
GO_TIME = 210.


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


def _segment(start, end, pack):
    duration = end.seconds - start.seconds
    along, right = end.along - start.along, end.right - start.right
    distance = math.hypot(along, right)
    # LocalTC publishes groundspeed to tenths of a knot.
    speed = round(distance * 3600 / (duration * NM), 1)
    heading = (pack.heading + math.degrees(math.atan2(right, along))) % 360 if distance else start.heading
    return replace(start, speed=speed, heading=heading, vertical_speed=(end.agl - start.agl) * 60 / duration)


@dataclass(frozen=True)
class Exercise:
    name: str
    frequency: float
    expected: tuple[str, ...]
    waypoints: tuple[Waypoint, ...]
    flaps: int = 0
    icao: str = "KPAE"

    def __post_init__(self):
        if not (isinstance(self.name, str) and self.name and isinstance(self.icao, str) and self.icao in PACKS
                and self.expected and all(isinstance(label, str) and label for label in self.expected)
                and isinstance(self.frequency, (float, int)) and 118 <= self.frequency <= 136.975
                and type(self.flaps) is int and 0 <= self.flaps <= 3 and 2 <= len(self.waypoints) <= 1000
                and self.waypoints[0].seconds == 0):
            raise ValueError("Invalid exercise metadata or starting time")
        previous = None
        for p in self.waypoints:
            if not (all(type(v) in (int, float) and math.isfinite(v) for v in
                        (p.seconds, p.along, p.right, p.agl, p.speed, p.heading, p.vertical_speed))
                    and 0 <= p.seconds <= 86400 and 0 <= p.agl <= 60000 - PACKS[self.icao].elevation
                    and max(abs(p.along), abs(p.right)) < 250000 and 0 <= p.speed <= 700
                    and 0 <= p.heading <= 360 and abs(p.vertical_speed) <= 10000 and type(p.brake) is bool
                    and not (p.brake and (p.speed or p.agl))):
                raise ValueError("Invalid waypoint")
            if previous:
                if p.seconds - previous.seconds < .001:
                    raise ValueError("Exercise times must increase")
                if _segment(previous, p, PACKS[self.icao]) != previous:
                    raise ValueError("Waypoint telemetry disagrees with trajectory")
            previous = p

    def state(self, elapsed: float) -> Aircraft:
        pack = PACKS[self.icao]
        start = self.waypoints[0]
        along, right, agl = start.along, start.right, start.agl
        for end in self.waypoints[1:]:
            if elapsed < end.seconds:
                f = max(0., (elapsed - start.seconds) / (end.seconds - start.seconds))
                along, right, agl = (start.along + f * (end.along - start.along),
                                     start.right + f * (end.right - start.right),
                                     start.agl + f * (end.agl - start.agl))
                break
            start = end
            along, right, agl = start.along, start.right, start.agl
        lat, lon = pack.coordinates(along, right)
        return Aircraft(latitude=lat, longitude=lon, altitude=pack.elevation + agl, field_elevation=pack.elevation,
                        speed=start.speed, heading=start.heading, climb_rate=start.vertical_speed,
                        parking_brake=start.brake, com1=self.frequency, flaps=self.flaps, icao=self.icao)


def exercise_from_dict(data):
    """Rehydrate an untrusted saved route with the same checks as built-in routes."""
    try:
        if not isinstance(data["expected"], (list, tuple)):
            raise ValueError("Invalid phase list")
        return Exercise(**{**data, "waypoints": tuple(Waypoint(**p) for p in data["waypoints"]),
                           "expected": tuple(data["expected"])})
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid saved exercise") from exc


def _route(pack, name, expected, points, flaps=0):
    legs = [_segment(a, b, pack) for a, b in zip(points, points[1:])]
    frequency = pack.frequency("Tower" if points[0].agl else "Ground")
    return Exercise(name, frequency, expected, (*legs, points[-1]), flaps, pack.icao)


def exercises_for(pack):
    threshold = pack.threshold
    left = pack.intersections[0]
    inbound = (pack.heading - 90) % 360
    taxi = _route(pack, "Parked to hold short", ("PARKED", "TAXI_OUT", "RUNWAY_HOLD"), (
        Waypoint(0, *pack.parking, 0, 0, inbound, 0, True),
        Waypoint(5, *pack.parking, 0, 10, inbound, 0),
        Waypoint(59.4, left, 60, 0, 0, inbound, 0, True),
        Waypoint(70, left, 60, 0, 0, inbound, 0, True),
    ))
    start = Waypoint(0, threshold - 5 * NM, 0, 1600, 75, pack.heading, -400)
    final = _route(pack, "Five-mile final to landing", ("APPROACH", "LANDING", "TAXI_IN"), (
        start,
        Waypoint(FINAL_TIME, threshold, 0, 0, 65, pack.heading, 0),
        Waypoint(FINAL_TIME + 12, threshold + 400, 0, 0, 15, pack.heading, 0),
        Waypoint(FINAL_TIME + 22, threshold + 477, 0, 0, 0, pack.heading, 0, True),
        Waypoint(FINAL_TIME + 30, threshold + 477, 0, 0, 0, pack.heading, 0, True),
    ), flaps=2)
    go = _route(pack, "Go-around", ("APPROACH", "LANDING", "DEPARTURE"), (
        start,
        Waypoint(GO_TIME, threshold - .625 * NM, 0, 200, 90, pack.heading, 1200),
        Waypoint(GO_TIME + 25, threshold, 0, 700, 90, pack.heading, 1200),
    ), flaps=2)
    return {exercise.name: exercise for exercise in (taxi, final, go)}


def ground_route(aircraft, exit_runway):
    """Turn at the next reachable intersection, stop clear or line up on the centreline."""
    pack = PACKS[aircraft.icao]
    along, right = pack.local_position(aircraft.latitude, aircraft.longitude)
    on_runway = bool(aircraft.values()["ON ANY RUNWAY"])
    if (aircraft.altitude != pack.elevation or aircraft.field_elevation != pack.elevation
            or abs(along) > pack.length / 2 + .01 or not -pack.width / 2 <= right <= 360
            or on_runway != exit_runway):
        raise ValueError("Start on the runway to exit or on the taxiway side to line up")
    points = [(along, right)]
    if exit_runway:
        direction = 1 if math.cos(math.radians(aircraft.heading - pack.heading)) >= 0 else -1
        reachable = [x for x in pack.intersections if direction * (x - along) >= -.01]
        if not reachable:
            raise ValueError("No exit ahead. Turn around or reposition the aircraft.")
        crossing = min(reachable, key=lambda x: abs(x - along))
        points.extend([(crossing, 0), (crossing, 150)])
        label, target, heading = "Exit runway", "TAXI_IN", (pack.heading + 90) % 360
    else:
        crossing = min(pack.intersections, key=lambda x: abs(x - along))
        if abs(crossing - along) > .01:
            points.extend([(along, 150), (crossing, 150)])
        points.append((crossing, 0))
        label, target, heading = "Line up", "RUNWAY_HOLD", pack.heading
    route = [Waypoint(0, along, right, 0, 0, aircraft.heading, 0)]
    for a, b in zip(points, points[1:]):
        if math.dist(a, b) > .01:
            duration = math.dist(a, b) / (10 * NM / 3600)
            route.append(Waypoint(route[-1].seconds + duration, *b, 0, 0, heading, 0))
    route[-1] = replace(route[-1], brake=True)
    route.append(replace(route[-1], seconds=route[-1].seconds + 5))
    return _route(pack, label, (target,), route, aircraft.flaps)


EXERCISES = exercises_for(KPAE)
TAXI, FINAL, GO_AROUND = EXERCISES.values()
THRESHOLD = KPAE.threshold
FINAL_START = FINAL.waypoints[0].along
GO_AGL, GO_ALONG = GO_AROUND.waypoints[1].agl, GO_AROUND.waypoints[1].along
SPEED, DESCENT = FINAL.waypoints[0].speed, -FINAL.waypoints[0].vertical_speed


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
