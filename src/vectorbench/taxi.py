"""Manual taxi, snap-to-pavement placement and connected checkpoint routes."""

from collections import defaultdict, deque
from dataclasses import dataclass, field
import heapq
import math

from .aircraft import Aircraft

KNOT = 1852 / 3600
MAX_TAXI_SPEED = 30.0
MAX_TAXI_VELOCITY = MAX_TAXI_SPEED * KNOT


@dataclass(kw_only=True)
class GroundAircraft(Aircraft):
    layout: object = field(repr=False)

    @property
    def airport(self):
        return self.layout


def bearing(a, b):
    return math.degrees(math.atan2(b[0] - a[0], a[1] - b[1])) % 360


def project(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    ratio = ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / (dx*dx + dy*dy or 1)
    t = min(1., max(0., ratio))
    return a[0]+t*dx, a[1]+t*dy


class Taxi:
    def __init__(self, layout, *, challenge=True):
        self.layout = layout
        self.challenge = challenge
        freq = next((mhz for kind, mhz, _ in layout.frequencies if kind == 5), None)
        if not freq:
            freq = next((mhz for kind, mhz, _ in layout.frequencies if kind == 6), 121.5)
        self.aircraft = GroundAircraft(layout=layout, icao=layout.icao, altitude=layout.elevation,
                                       field_elevation=layout.elevation, com1=freq, speed=0)
        self.graph = defaultdict(list)
        self.edges = list(layout.edges)
        for a, b, width, parking, name in self.edges:
            if not parking:
                self.graph[a].append(b)
                self.graph[b].append(a)
        self.origin = next((edge for edge in self.edges if edge[3] and edge[0] in self.graph
                            and math.dist(*edge[:2]) > 10),
                           next(e for e in self.edges if not e[3]))
        self.edges.extend((a, b, width, False, f"RWY {p}/{s}") for a, b, width, p, s in layout.runways)
        self.trail = deque(maxlen=140)
        self.restart()

    def restart(self):
        a, b, _, parking, _ = self.origin
        self._place(b if parking else a, self.origin)

    def _place(self, point, edge):
        self.x, self.y = point
        self.travel = self.seconds = self.velocity = 0.
        self.trail.clear()
        self.trail.append(point)
        self.score = 0
        self.won = False
        self.goal = None
        self.route = []
        if self.challenge:
            self.new_goal(edge)
        target = self.route[1] if len(self.route) > 1 else max(edge[:2], key=lambda q: math.dist(q, point))
        self.heading = bearing(point, target)
        self.sync()
        self.aircraft.validate()

    def nearest(self, point):
        best = math.inf
        for edge in self.edges:
            q = project(point, *edge[:2])
            distance = math.dist(q, point)
            if distance < best:
                best, selected, nearest = distance, edge, q
        return best, selected, nearest

    def reposition(self, x, y, tolerance=20):
        gap, edge, point = self.nearest((x, y))
        if gap > max(tolerance, edge[2]/2):
            return False
        self._place(point, edge)
        return True

    def new_goal(self, edge=None):
        """Pick a reachable point about 220 m away, following taxi paths only."""
        start = self.x, self.y
        self.won = False
        self.goal = start
        self.route = [start]
        queue = []
        if edge is None:
            _, edge, start = self.nearest(start)
        if edge[4].startswith("RWY "):
            return
        for q in edge[:1] if edge[3] else edge[:2]:
            heapq.heappush(queue, (math.dist(start, q), q, [start] if q == start else [start, q]))
        seen = set()
        best = math.inf
        while queue:
            length, q, route = heapq.heappop(queue)
            if q in seen:
                continue
            seen.add(q)
            distance = math.dist(start, q)
            penalty = abs(length-220) + max(0, 120-distance)
            if distance > 24 and penalty < best:
                best, self.goal, self.route = penalty, q, route
            if length < 500:
                for other in self.graph[q]:
                    if other not in seen:
                        heapq.heappush(queue, (length+math.dist(q, other), other, route+[other]))

    def sync(self):
        a = self.aircraft
        a.latitude, a.longitude = self.layout.coordinates(self.x, self.y)
        a.heading = self.heading
        a.speed = self.velocity / KNOT
        a.parking_brake = not self.velocity
        gap, edge, _ = self.nearest((self.x, self.y))
        self.surface = ("Runway" if self.layout.on_runway(a.latitude, a.longitude) else
                        "Off taxi path" if gap > edge[2]/2 else "Parking" if edge[3] else
                        f"Taxiway {edge[4]}".strip())

    def stop(self):
        self.velocity = 0.
        self.sync()

    def advance(self, seconds, forward, left, right):
        if not (self.velocity or forward or left or right):
            return
        while seconds > 0:
            dt = min(.025, seconds)
            seconds -= dt
            speed = max(0., min(MAX_TAXI_VELOCITY, self.velocity + dt*(3.5 if forward else -7)))
            middle = (speed + self.velocity)/2
            turn = (int(right)-int(left)) * (.47 + .32*middle/MAX_TAXI_VELOCITY) * dt
            angle = math.radians(self.heading) + turn/2
            self.heading = (self.heading + math.degrees(turn)) % 360
            self.velocity = speed
            self.x += math.sin(angle)*middle*dt
            self.y -= math.cos(angle)*middle*dt
            self.travel += middle*dt
            if middle and (not self.won or not self.challenge):
                self.seconds += dt
            point = self.x, self.y
            if math.dist(self.trail[-1], point) >= 2:
                self.trail.append(point)
            if self.challenge and not self.won and len(self.route) > 1 and math.dist(point, self.goal) < 12:
                self.won = True
                self.score += 1
        self.sync()
