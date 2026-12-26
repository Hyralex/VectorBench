"""Session flight samples on the simulation clock."""

from dataclasses import dataclass

from .navigation import vector


@dataclass(frozen=True, slots=True)
class FlightSample:
    seconds: float
    latitude: float
    longitude: float
    altitude: float
    segment: int
    distance_nm: float


class FlightHistory:
    interval = 1.0

    def __init__(self, aircraft):
        self.reset(aircraft)

    def reset(self, aircraft):
        self.generation = getattr(self, "generation", 0) + 1
        self.seconds = 0.0
        self.segment = 0
        self.origin_elevation = aircraft.field_elevation
        self.distance_nm = 0.0
        self.takeoff_nm = 0.0 if aircraft.altitude > aircraft.field_elevation else None
        self.samples = []
        self.last_sample_time = 0.0
        self.stationary_end = None
        self.record(aircraft)

    def sample(self, aircraft):
        return FlightSample(self.seconds, aircraft.latitude, aircraft.longitude,
                            aircraft.altitude, self.segment, self.distance_nm)

    def record(self, aircraft):
        self.latest = self.sample(aircraft)
        if self.stationary_end is not None and self.stationary_end != self.latest and self.stationary_end != self.samples[-1]:
            self.samples.append(self.stationary_end)
        if not self.samples or self.samples[-1] != self.latest:
            self.samples.append(self.latest)
        self.last_sample_time = self.seconds
        self.stationary_end = None

    def advance(self, seconds, aircraft):
        self.seconds += seconds
        previous = self.latest.latitude, self.latest.longitude
        current = aircraft.latitude, aircraft.longitude
        if current != previous:
            self.distance_nm += vector(previous, current)[1]
        if self.takeoff_nm is None and aircraft.altitude > aircraft.field_elevation:
            self.takeoff_nm = self.distance_nm
        self.latest = self.sample(aircraft)
        if self.seconds - self.last_sample_time >= self.interval - 1e-8:
            previous = self.samples[-1]
            same = (previous.latitude, previous.longitude, previous.altitude, previous.segment) == (
                self.latest.latitude, self.latest.longitude, self.latest.altitude, self.latest.segment)
            if same:
                self.stationary_end = self.latest
            else:
                if self.stationary_end is not None:
                    self.samples.append(self.stationary_end)
                self.samples.append(self.latest)
                self.stationary_end = None
            self.last_sample_time = self.seconds

    def relocate(self, aircraft):
        self.stationary_end = None
        if self.samples[-1] != self.latest:
            self.samples.append(self.latest)
        self.segment += 1
        self.takeoff_nm = self.distance_nm if aircraft.altitude > aircraft.field_elevation else None
        self.record(aircraft)

    def points(self):
        if self.latest == self.samples[-1]:
            return self.samples
        return [*self.samples, self.latest]
