"""Synthetic airborne flight guidance for ATC exercises. No wall clock or UI."""

import math

from .aircraft import Aircraft

MAX_STEP = 0.05
MAX_BANK = 25
ROLL_RATE = 8
MAX_TURN_RATE = 3
ACCELERATION = 2
DECELERATION = 3
VS_SLEW = 300
MIN_SPEED, MAX_SPEED = 40, 300
MAX_VS = 3000
CEILING = 60000
DEFAULT_VS = 700


def heading_error(selected, actual):
    delta = (selected - actual) % 360
    return delta if delta <= 180 else delta - 360


def _slew(actual, target, maximum):
    if abs(target - actual) <= maximum + 1e-9:
        return target
    return max(actual - maximum, min(actual + maximum, target))


def _turn_rate(bank, speed):
    rate = math.degrees(9.81 * math.tan(math.radians(bank)) / (speed * 0.514444))
    return max(-MAX_TURN_RATE, min(MAX_TURN_RATE, rate))


def _check(name, value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low:g} and {high:g}")


class Guidance:
    def __init__(self, aircraft: Aircraft, *, max_bank=MAX_BANK, max_speed=MAX_SPEED, speed_rate=None):
        aircraft.validate()
        if aircraft.altitude <= aircraft.field_elevation:
            raise ValueError("Guided flight requires an airborne aircraft.")
        if not aircraft.engine_running:
            raise ValueError("Start the engine before engaging Guided.")
        _check("IAS (kt)", aircraft.speed, MIN_SPEED, 700 if speed_rate is not None else max(MAX_SPEED,max_speed))
        _check("VS (ft/min)", aircraft.climb_rate, -MAX_VS, MAX_VS)
        self.aircraft = aircraft
        self.heading = aircraft.heading % 360
        self.speed = aircraft.speed
        self.altitude = None if aircraft.climb_rate else aircraft.altitude
        self.climb_rate = aircraft.climb_rate
        self.remembered = abs(aircraft.climb_rate) or DEFAULT_VS
        self.bank = 0.
        self.ground_contact = False
        self.configure_limits(max_bank,max_speed,speed_rate)

    def configure_limits(self, max_bank, max_speed, speed_rate=None):
        _check("Maximum bank",max_bank,5,60)
        _check("Maximum speed",max_speed,MIN_SPEED,700)
        if speed_rate is not None:
            _check("Speed rate",speed_rate,.1,50)
        self.max_bank=max_bank
        self.max_speed=max_speed
        self.speed_rate=speed_rate
        self.speed=min(self.speed,max_speed)

    def snapshot(self):
        return {name: getattr(self, name) for name in
                ("heading", "speed", "altitude", "climb_rate", "remembered", "bank")}

    @classmethod
    def restore(cls, aircraft, data):
        result = cls(aircraft)
        if not isinstance(data, dict) or data.keys() != result.snapshot().keys():
            raise ValueError("Invalid guidance fields")
        result.select("speed", data["speed"])
        result.select("heading", data["heading"])
        _check("Bank", data["bank"], -MAX_BANK, MAX_BANK)
        _check("Remembered VS", data["remembered"], 0, MAX_VS)
        _check("VS", data["climb_rate"], -MAX_VS, MAX_VS)
        if not data["remembered"]:
            raise ValueError("Remembered VS cannot be zero")
        alt = data["altitude"]
        if alt is not None:
            _check("Altitude", alt, aircraft.field_elevation, CEILING)
            if alt != aircraft.altitude and (alt - aircraft.altitude) * data["climb_rate"] <= 0:
                raise ValueError("Selected VS must point toward the selected altitude")
        result.altitude = alt
        result.bank = data["bank"]
        result.climb_rate = data["climb_rate"]
        result.remembered = data["remembered"]
        return result

    def select(self, name, value):
        a = self.aircraft
        if name == "heading":
            _check("Heading (°)", value, 0, 360)
            self.heading = value % 360
        elif name == "speed":
            _check("IAS (kt)", value, MIN_SPEED, self.max_speed)
            self.speed = value
        elif name == "altitude":
            _check("Altitude (ft)", value, a.field_elevation, CEILING)
            if value == a.altitude:
                self.select("climb_rate", 0)
            else:
                self.altitude = value
                self.climb_rate = math.copysign(self.remembered, value - a.altitude)
        elif name == "climb_rate":
            _check("VS (ft/min)", value, -MAX_VS, MAX_VS)
            self.climb_rate = value
            if not value:
                self.altitude = None if a.climb_rate else a.altitude
            else:
                self.remembered = abs(value)
                if self.altitude is not None and value * (self.altitude - a.altitude) <= 0:
                    self.altitude = None
        else:
            raise ValueError(f"Unknown selection {name}")

    @property
    def lateral(self):
        error = heading_error(self.heading, self.aircraft.heading)
        if not error and not self.bank:
            return "HDG HOLD"
        return "TURN R" if (error or self.bank) > 0 else "TURN L"

    @property
    def vertical(self):
        if self.altitude is None:
            return "VS ONLY · NO ALT TARGET" if self.climb_rate else "LEVELING"
        remaining = self.altitude - self.aircraft.altitude
        if not remaining:
            return "ALT HOLD"
        if self.climb_rate ** 2 > 120 * VS_SLEW * abs(remaining):
            return "ALT CAP"
        return "CLIMB" if remaining > 0 else "DESCENT"

    def _turn(self, dt, speed):
        a = self.aircraft
        error = heading_error(self.heading, a.heading)
        # Predict degrees still to turn during a roll to wings level.
        rollout = _turn_rate(self.bank / 2, speed) * abs(self.bank) / ROLL_RATE
        command = max(-self.max_bank, min(self.max_bank, 2 * error))
        if error * rollout > 0 and abs(rollout) >= abs(error):
            command = 0
        bank = _slew(self.bank, command, ROLL_RATE * dt)
        delta = _turn_rate((self.bank + bank) / 2, speed) * dt
        self.bank = bank
        if (abs(error) <= .15 and abs(bank) < .5) or (error * delta > 0 and abs(delta) >= abs(error)):
            self.bank = 0
            return error, self.heading
        return delta, (a.heading + delta) % 360

    def _vertical(self, dt):
        a = self.aircraft
        command = self.climb_rate
        if self.altitude is not None:
            remaining = self.altitude - a.altitude
            limit = math.sqrt(120 * VS_SLEW * abs(remaining))
            command = math.copysign(min(abs(command), limit), remaining)
        vs = _slew(a.climb_rate, command, VS_SLEW * dt)
        height = a.altitude + (a.climb_rate + vs) * dt / 120
        if self.altitude is not None and (self.altitude - height) * remaining <= 0:
            height, vs = self.altitude, 0
        if height <= a.field_elevation:
            self.ground_contact = True
            self.bank = 0
            return a.field_elevation, 0
        if height >= CEILING and vs >= 0:
            if self.climb_rate >= 0:
                self.altitude = CEILING
            return CEILING, 0
        if self.altitude is None and not self.climb_rate and not vs:
            self.altitude = height
        return min(height, CEILING), vs

    def advance(self, seconds):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Expected finite nonnegative elapsed time")
        a = self.aircraft
        while seconds > 0 and not self.ground_contact:
            dt = min(seconds, MAX_STEP)
            seconds -= dt
            rate = self.speed_rate if self.speed_rate is not None else (ACCELERATION if self.speed >= a.speed else DECELERATION)
            speed = _slew(a.speed, self.speed, rate * dt)
            mid_speed = (a.speed + speed) / 2
            delta, heading = self._turn(dt, mid_speed)
            height, vs = self._vertical(dt)
            # Reuse the direct spherical integrator at midpoint speed and bearing.
            a.speed, a.heading, a.climb_rate = mid_speed, a.heading + delta / 2, 0
            a.advance(dt)
            a.speed, a.heading, a.altitude, a.climb_rate = speed, heading, height, vs
        if seconds > 0:
            a.advance(seconds)
