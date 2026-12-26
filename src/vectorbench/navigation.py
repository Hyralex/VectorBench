"""Synthetic route and approach guidance for VectorBench's still-air model."""

from dataclasses import dataclass
import math

from .guidance import MAX_TURN_RATE, MAX_VS, heading_error
from .taxi import KNOT, bearing

SLOPE = math.tan(math.radians(3)) * 1852 / .3048
FINAL_CHECK = 200  # feet above the synthetic field
FLARE_HEIGHT = 25
BRAKING_RATE = 7  # synthetic knots per second


@dataclass(frozen=True)
class Approach:
    layout: object
    label: str
    threshold: tuple
    course: float
    length: float
    width: float

    def position(self, nm):
        x, y = self.threshold
        angle = math.radians(self.course)
        lat, lon = self.layout.coordinates(x - nm*1852*math.sin(angle), y + nm*1852*math.cos(angle))
        return lat, lon, self.layout.elevation + 50 + nm*SLOPE

    def deviation(self, aircraft):
        x, y = self.layout.xy(aircraft.latitude, aircraft.longitude)
        dx = (x - self.threshold[0]) / 1852
        dy = (y - self.threshold[1]) / 1852
        angle = math.radians(self.course)
        distance = dy*math.cos(angle) - dx*math.sin(angle)
        lateral = dx*math.cos(angle) + dy*math.sin(angle)
        return distance, lateral, aircraft.altitude - (self.layout.elevation + 50 + distance*SLOPE)


def runways(layout):
    result = {}
    for start, end, width, primary, secondary in layout.runways:
        if math.dist(start, end) < 1:
            continue
        for label, a, b in ((primary, start, end), (secondary, end, start)):
            if label:
                result[label] = Approach(layout, label, a, bearing(a, b), math.dist(a, b), width)
    return result


def vector(origin, destination):
    """Initial true course and great-circle distance in NM."""
    lat, lon = map(math.radians, origin)
    end, east = map(math.radians, destination)
    delta = east - lon
    x = math.sin(delta)*math.cos(end)
    y = math.cos(lat)*math.sin(end) - math.sin(lat)*math.cos(end)*math.cos(delta)
    dot = math.sin(lat)*math.sin(end) + math.cos(lat)*math.cos(end)*math.cos(delta)
    return math.degrees(math.atan2(x, y)) % 360, 3440.065*math.atan2(math.hypot(x, y), dot)


def coords(point):
    return point.latitude, point.longitude


class Navigation:
    def __init__(self, model):
        self.model = model
        self.index = None
        self.approach = None
        self.points = ()
        self.loc = self.gs = False
        self.status = ""

    @property
    def active(self):
        return self.index is not None or self.approach is not None

    def disconnect(self, reason="HDG"):
        g = self.model.guidance
        if self.active and g and not g.ground_contact:
            g.select("heading", g.aircraft.heading)
            if self.gs:
                g.select("climb_rate", 0)
            self.model.sync_targets()
        self.index = self.approach = None
        self.points = ()
        self.loc = self.gs = False
        self.status = reason

    def check_flight(self):
        if not self.model.guidance or not self.model.aircraft.engine_running:
            raise ValueError("Engage in flight with the engine running.")

    def engage(self, plan, index, direct=False):
        self.check_flight()
        if plan is None or index is None or not 0 <= index < len(plan.points):
            raise ValueError("Select a waypoint in Flight Plan.")
        points = plan.points
        if not points[index].valid:
            raise ValueError("Waypoint coordinates unavailable.")
        if not direct and (index == 0 or not points[index-1].valid):
            raise ValueError("Select a continuous leg or use Direct.")
        self.disconnect()
        self.points = points
        self.index = index
        self.origin = coords(self.model.aircraft if direct else points[index-1])
        self.status = "LNAV armed"

    def arm(self, approach):
        self.check_flight()
        if approach is None:
            raise ValueError("Select a runway.")
        a = self.model.aircraft
        distance, lateral, vertical = approach.deviation(a)
        if not .5 < distance <= 25 or abs(lateral) > distance*.6 or abs(heading_error(approach.course, a.heading)) > 60:
            raise ValueError("Intercept inbound within 25 NM and 60°.")
        if a.altitude <= approach.layout.elevation + FINAL_CHECK:
            raise ValueError("Too low for synthetic APP.")
        if a.layout is not approach.layout or a.field_elevation != approach.layout.elevation:
            self.model.arrive_at(approach.layout)
        self.disconnect()
        self.approach = approach
        self.model.select("speed", 110)
        self.previous_vertical = vertical
        self.status = "Synthetic LOC + GS armed"

    def update(self):
        a = self.model.aircraft
        if not a.engine_running:
            self.disconnect("Engine off · HDG")
        elif self.approach:
            self.follow_approach(a)
        elif self.index is not None:
            self.follow_route(a)

    def follow_route(self, a):
        g = self.model.guidance
        target = self.points[self.index]
        track, distance = vector(coords(a), coords(target))
        inbound, length = vector(coords(target), self.origin)
        reverse, _ = vector(coords(target), coords(a))
        offset = math.radians(heading_error(reverse, inbound))
        cross = -distance * math.sin(offset)
        remaining = distance * math.cos(offset)
        next_index = self.index + 1
        following = self.points[next_index] if next_index < len(self.points) else None
        lead = .05
        if following and following.valid:
            outbound, next_length = vector(coords(target), coords(following))
            turn = abs(heading_error(outbound, inbound + 180))
            rate = min(math.radians(MAX_TURN_RATE), 9.81*math.tan(math.radians(g.max_bank))/(a.speed*KNOT))
            radius = a.speed / (3600*rate)
            if turn < 135:
                lead = max(lead, min(length*.45, next_length*.45, radius*math.tan(math.radians(turn/2))))
        if distance <= lead or (remaining <= 0 and distance < .1):
            if not following or not following.valid:
                self.disconnect("Route complete · HDG" if not following else "Route gap · HDG")
                return
            self.index = next_index
            self.origin = coords(target)
            return
        # Fly to the end fix if beyond the leg, otherwise intercept its great circle.
        if remaining > 0 and length > .001:
            correction = math.degrees(math.atan2(cross, max(.3, a.speed/180)))
            track -= math.degrees(offset) + max(-45, min(45, correction))
        g.select("heading", track % 360)
        self.status = f"LNAV {target.ident[:10]} · {distance:.1f} NM · XTK {cross:+.2f}"

    def go_around(self):
        self.disconnect("Go-around · select heading and altitude")
        self.model.select("target_altitude", self.model.aircraft.field_elevation + 1500)
        self.model.select("climb_rate", 900)

    def follow_approach(self, a):
        app = self.approach
        g = self.model.guidance
        distance, lateral, vertical = app.deviation(a)
        height = a.altitude - app.layout.elevation
        alignment = abs(heading_error(app.course, a.heading))
        if not self.gs and distance <= .5:
            self.go_around()
            return
        if height <= FINAL_CHECK:
            # Reserve space for the threshold crossing, flare and braking.
            stopping_metres = a.speed**2 * KNOT / (2 * BRAKING_RATE)
            if (not self.gs or not a.gear_down or alignment > 5
                    or abs(lateral)*1852 > app.width*.4
                    or -distance*1852 + stopping_metres > app.length
                    or (height <= FLARE_HEIGHT and distance > 0)
                    or app.length < 480 + stopping_metres
                    or (height > FLARE_HEIGHT and abs(vertical) > 20)):
                self.go_around()
                return
        elif distance <= 0 or distance > 25 or abs(lateral) > max(.15, distance*.6) or alignment > 65:
            self.disconnect("Signal lost · HDG")
            return
        correction = math.degrees(math.atan2(lateral, max(.2, a.speed/300)))
        g.select("heading", (app.course - max(-30, min(30, correction))) % 360)
        if abs(lateral) < .08 and abs(heading_error(app.course, a.heading)) < 10:
            self.loc = True
        if self.loc and abs(lateral) > .3:
            self.disconnect("LOC lost · HDG")
            return
        if not self.gs and self.loc and -10 <= vertical <= 1 and self.previous_vertical <= vertical and distance <= 15:
            self.gs = True
            a.gear_down = True
            a.flaps = max(a.flaps, 2)
        self.previous_vertical = vertical
        if self.gs:
            if height <= FLARE_HEIGHT:
                # Reduce sink progressively while keeping a positive closure rate.
                sink = a.speed*SLOPE/60
                g.select("climb_rate", -max(120, sink*math.sqrt(height/FLARE_HEIGHT)))
                self.status = f"Sim {app.label} · Flare · {height:.0f} ft"
                return
            command = -a.speed*SLOPE/60 - vertical*6
            if abs(command) > MAX_VS or abs(vertical) > 150:
                self.disconnect("GS lost · HDG")
                return
            g.altitude = None
            g.select("climb_rate", command)
        loc = "LOC" if self.loc else "LOC arm"
        gs = "GS AUTO" if self.gs else "GS arm"
        self.status = f"Sim {app.label} · {loc} {lateral:+.2f} NM · {gs} {vertical:+.0f} ft · {distance:.1f} NM"
