"""Versioned scenario snapshots and deterministic offline regression checks."""

from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from .aircraft import Aircraft
from .exercises import ExerciseClock, exercise_from_dict
from .guidance import Guidance
from .simulation import Simulation


def _aircraft(data):
    a = Aircraft(**data)
    for f in fields(a):
        value = getattr(a, f.name)
        if isinstance(f.default, (str, bool)) and type(value) is not type(f.default):
            raise ValueError(f"Invalid {f.name}")
        if type(f.default) is int and type(value) is not int:
            raise ValueError(f"Expected integer {f.name}")
        if type(f.default) is float and type(value) not in (int, float):
            raise ValueError(f"Expected number {f.name}")
    a.validate()
    return a


def _time(n):
    if type(n) not in (float, int) or not 0 <= n <= 86400:
        raise ValueError("Scenario times must be within 0–86400 seconds")
    return n


@dataclass
class Scenario:
    data: dict

    @classmethod
    def capture(cls, sim):
        if sim.ground_stopped:
            raise ValueError("Resume taxi or enter Manual before saving")
        ex = sim.exercise
        if ex and ex.complete:
            raise ValueError("Reset the completed exercise before saving")
        remaining = sim.events[-1]["at"] - sim.elapsed if sim.events else 0
        duration = ex.exercise.waypoints[-1].seconds - ex.elapsed if ex else max(180, remaining)
        return cls(dict(version=1, aircraft=asdict(sim.aircraft),
                        guidance=sim.guidance.snapshot() if sim.guidance else None,
                        exercise=asdict(ex.exercise) if ex else None,
                        offset=ex.elapsed if ex else 0,
                        traffic=asdict(sim.diagnostics.traffic) if sim.diagnostics.traffic else None,
                        events=[dict(e, at=max(0, e["at"] - sim.elapsed)) for e in sim.events],
                        duration=duration,
                        expect={}))

    def save(self, path):
        Path(path).write_text(json.dumps(self.data, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    @classmethod
    def read(cls, path):
        path = Path(path)
        if path.stat().st_size > 2_000_000:
            raise ValueError("Scenario exceeds 2 MB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("Expected VectorBench scenario version 1")
        scenario = cls(data)
        try:
            if not isinstance(data.get("expect", {}), dict):
                raise ValueError("Expected an object for expect")
            scenario.trial()
        except (TypeError, AttributeError, IndexError, KeyError, OverflowError) as error:
            raise ValueError(f"Invalid scenario: {error}") from error
        return scenario

    def load(self, sim, name):
        sim.scenario = self
        sim.original = None
        sim.loaded_preset = name
        sim.initial = _aircraft(self.data["aircraft"])
        sim.motion.rate = 1
        sim.reset()

    def restore(self, sim):
        data = self.data
        sim.aircraft.apply(_aircraft(data["aircraft"]))
        if data.get("exercise") is not None:
            ex = exercise_from_dict(data["exercise"])
            offset = _time(data.get("offset", 0))
            if offset >= ex.waypoints[-1].seconds or ex.icao != sim.aircraft.icao or data.get("guidance"):
                raise ValueError("Inconsistent exercise snapshot")
            saved = replace(sim.aircraft)
            sim.exercise = ExerciseClock(ex, sim.aircraft)
            sim.exercise.elapsed = offset
            sim.aircraft.apply(saved)
        if data.get("guidance") is not None:
            sim.guidance = Guidance.restore(sim.aircraft, data["guidance"])
        sim.diagnostics.traffic = _aircraft(data["traffic"]) if data.get("traffic") is not None else None
        if not isinstance(data.get("events", []), list) or len(data.get("events", [])) > 5000:
            raise ValueError("Expected up to 5,000 timed events")
        sim.events = list(data.get("events", []))
        previous = 0
        for event in sim.events:
            at = _time(event["at"])
            if not previous <= at <= _time(data["duration"]):
                raise ValueError("Events must be ordered and within duration")
            previous = at
            if sim.exercise and event["action"] not in ("com1", "com2", "squawk", "traffic"):
                raise ValueError("Exercise events can change only radios or traffic")
            if event["action"] == "squawk" and not isinstance(event.get("value"), str):
                raise ValueError("Squawk must be a four-digit string")
            if event["action"] == "traffic" and type(event.get("value")) is not bool:
                raise ValueError("Expected boolean for traffic")
            if event["action"] in ("com1", "com2") and type(event.get("value")) not in (float, int):
                raise ValueError("Expected MHz for radio event")

    def trial(self):
        sim = Simulation(Aircraft(), clock=lambda: 0)
        self.load(sim, "Replay")
        duration = _time(self.data["duration"])
        if sim.exercise and duration > sim.exercise.exercise.waypoints[-1].seconds - sim.exercise.elapsed + 1e-7:
            raise ValueError("Duration exceeds remaining exercise time")
        sim._running(True)
        samples = []
        for t in sorted({0, duration, *(e["at"] for e in sim.events), *range(1, math.ceil(duration), 5)}):
            sim.advance(t - sim.elapsed, strict=True)
            samples.append((t, asdict(sim.aircraft), sim.mode,
                            asdict(sim.diagnostics.traffic) if sim.diagnostics.traffic else None))
        return samples

    def report(self):
        first = self.trial()
        second = self.trial()
        actual = first[-1][1]
        failures = [] if first == second else ["Replay diverged"]
        for key, value in self.data.get("expect", {}).items():
            if key not in actual or actual[key] != value:
                failures.append(f"{key}: expected {value}, got {actual.get(key)}")
        return dict(timestamp=datetime.now(timezone.utc).isoformat(), passed=not failures,
                    failures=failures, samples=len(first), final=actual)
