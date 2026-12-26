"""Single owner of flight mode, reset point and simulated time."""

import time
from dataclasses import replace

from .aircraft import Aircraft, MotionClock
from .airport import PACKS
from .exercises import ExerciseClock, exercises_for
from .guidance import Guidance
from .server import Diagnostics


class Simulation:
    def __init__(self, aircraft, diagnostics=None, clock=time.monotonic):
        self.aircraft = aircraft
        self.startup = replace(aircraft)
        self.diagnostics = diagnostics or Diagnostics()
        self.motion = MotionClock(aircraft, clock, self.advance)
        self.guidance = self.exercise = self.original = self.stopped = None
        self.initial = replace(aircraft)
        self.loaded_preset = "Initial"
        self.notice = ""
        self.elapsed = 0.
        self.scenario = None
        self.events = []
        self.generation = 0

    @property
    def pack(self):
        return PACKS[self.aircraft.icao]

    @property
    def ground_stopped(self):
        return self.stopped is not None

    @property
    def mode(self):
        return "Exercise" if self.exercise else "Guided" if self.guidance else "Direct"

    def announce(self, message):
        self.notice = message
        self.diagnostics.record(message)

    def tick(self):
        self.motion.tick()

    def _running(self, flag):
        self.motion.running = flag
        if self.exercise:
            self.exercise.running = flag

    def toggle(self):
        self.tick()
        if self.ground_stopped:
            self.resume_ground()
            return
        if self.exercise and self.exercise.complete:
            self.reset()
        self._running(not self.motion.running)
        self.announce("Running" if self.motion.running else "Held")

    def advance(self, seconds, *, strict=False):
        """Advance exactly to each scheduled input before applying it."""
        end = self.elapsed + seconds
        while self.events and self.events[0]["at"] <= end:
            event = self.events[0]
            self._advance(event["at"] - self.elapsed)
            self.events.pop(0)
            try:
                self.command(event["action"], event.get("value"))
            except ValueError as exc:
                if strict:
                    raise
                self.notice = f"Skipped {event['action']}: {exc}"
                self.diagnostics.record(self.notice, "rejected")
        self._advance(end - self.elapsed)

    def _advance(self, seconds):
        if seconds <= 0:
            return
        previous = (self.aircraft.altitude == self.aircraft.field_elevation,
                    self.aircraft.parking_brake, self.aircraft.values()["ON ANY RUNWAY"])
        if self.exercise:
            if self.exercise.complete:
                return
            seconds = min(seconds, self.exercise.exercise.waypoints[-1].seconds - self.exercise.elapsed)
            self.exercise.advance(seconds)
            if self.exercise.complete:
                self._running(False)
                self.announce("Exercise complete")
        elif self.guidance:
            self.guidance.advance(seconds)
            if self.guidance.ground_contact:
                self.guidance = None
                self.announce("Ground contact · Direct")
        else:
            self.aircraft.advance(seconds)
        if self.diagnostics.traffic:
            self.diagnostics.traffic.advance(seconds)
        self.elapsed += seconds
        current = (self.aircraft.altitude == self.aircraft.field_elevation,
                   self.aircraft.parking_brake, self.aircraft.values()["ON ANY RUNWAY"])
        for old, new, labels in zip(previous, current, (("Airborne", "Ground contact"),
                                                       ("Brake released", "Brake set"),
                                                       ("Runway clear", "On runway"))):
            if old != new:
                self.diagnostics.record(labels[new])

    def command(self, action, value=None):
        if action == "guided":
            guide = Guidance(self.aircraft)
            if self.exercise:
                running = self.motion.running
                self._manual()
                self._running(running)
            self.guidance = guide
            self.announce("Guided flight")
        elif action == "direct":
            if self.exercise:
                self._manual()
            self.guidance = None
            self.announce(f"Direct · continuing at {self.aircraft.climb_rate:+.0f} ft/min")
        elif action in ("speed", "heading", "altitude", "climb_rate"):
            if not self.guidance:
                raise ValueError("Engage Guided first")
            self.guidance.select(action, value)
            self.announce(f"Selected {action.replace('_', ' ')} {value:g}")
        elif action in ("com1", "com2", "squawk"):
            self.aircraft.apply(replace(self.aircraft, **{action: value}))
            self.announce(f"{action.upper()} → {value}")
        elif action == "traffic":
            self.set_traffic(value)
        else:
            raise ValueError(f"Unknown action {action}")

    def engage(self):
        self.tick()
        if not self.guidance:
            self.command("guided")

    def direct(self):
        self.tick()
        self.command("direct")

    def select(self, name, value):
        self.tick()
        self.command(name, value)

    def _manual(self):
        self._running(False)
        self.exercise = self.guidance = self.original = self.stopped = self.scenario = None
        self.events = []
        self.loaded_preset = "Manual"
        self.initial = replace(self.aircraft)
        self.elapsed = 0.
        self.generation += 1

    def leave_exercise(self):
        self.tick()
        self._manual()
        self.announce("Manual · held")

    def change_pack(self, icao):
        if icao != self.pack.icao:
            self.load_exercise(next(iter(exercises_for(PACKS[icao]).values())))
            self.leave_exercise()
            self.loaded_preset = f"{icao} parked"

    def load_exercise(self, exercise):
        self.original = exercise
        self.scenario = None
        self.initial = exercise.state(0)
        self.loaded_preset = exercise.name
        self.reset()

    def intervene(self, exercise):
        self.tick()
        a = self.aircraft
        saved = replace(a)
        self.exercise = ExerciseClock(exercise, a)
        a.apply(replace(saved, latitude=a.latitude, longitude=a.longitude, altitude=a.altitude,
                        field_elevation=a.field_elevation, heading=a.heading, speed=a.speed,
                        climb_rate=a.climb_rate, parking_brake=a.parking_brake))
        self.stopped = self.guidance = None
        self.events = []
        self.motion.rate = 1
        self._running(True)
        self.announce(exercise.name)

    def stop_ground(self):
        self.tick()
        a = self.aircraft
        if self.ground_stopped or a.altitude > a.field_elevation:
            return
        self.stopped = a.speed, a.parking_brake
        a.speed, a.parking_brake = 0., True
        self._running(False)
        self.announce("Holding position")

    def resume_ground(self):
        self.tick()
        if self.stopped:
            self.aircraft.speed, self.aircraft.parking_brake = self.stopped
            self.stopped = None
            self._running(not (self.exercise and self.exercise.complete))
            self.announce("Resumed taxi")

    def set_traffic(self, enabled):
        """Start a straight crossing 4 NM west of the current position."""
        if enabled:
            a = self.aircraft
            target = Aircraft(icao=a.icao, latitude=a.latitude, longitude=a.longitude,
                              altitude=min(60000., a.altitude + 1000), field_elevation=a.field_elevation,
                              heading=270, callsign="N42VB", speed=120, gear_down=False)
            target.advance(120)
            target.heading = 90
            self.diagnostics.traffic = target
        else:
            self.diagnostics.traffic = None
        self.announce("Traffic N42VB started" if enabled else "Traffic off")

    def preset_state(self, name):
        if name == "Initial":
            return replace(self.startup)
        a = Aircraft.preset(name)
        if self.pack.icao != "KPAE":
            a.icao = self.pack.icao
            a.latitude, a.longitude = self.pack.lat, self.pack.lon
            a.altitude += self.pack.elevation - a.field_elevation
            a.field_elevation = self.pack.elevation
        return a

    def load_initial(self, name, aircraft):
        self.original = self.scenario = None
        self.initial = replace(aircraft)
        self.loaded_preset = name
        self.reset()

    def reset(self):
        self._running(False)
        self.motion.previous = self.motion.clock()
        self.elapsed = 0.
        self.events = []
        self.exercise = self.guidance = self.stopped = None
        self.aircraft.apply(self.initial)
        if self.original:
            self.exercise = ExerciseClock(self.original, self.aircraft)
            self.motion.rate = 1
        if self.scenario:
            self.scenario.restore(self)
        elif self.diagnostics.traffic:
            self.set_traffic(True)
        self.generation += 1
        self.announce(f"Reset · {self.loaded_preset}")
