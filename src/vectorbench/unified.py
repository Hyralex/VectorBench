"""One aircraft from parking through takeoff, flight and rollout."""

import math
from .taxi import Taxi, KNOT, MAX_TAXI_SPEED, project, bearing
from .guidance import Guidance, heading_error
from .history import FlightHistory
from .navigation import BRAKING_RATE, Navigation

ROTATION_SPEED = 110.0
TAKEOFF_ACCELERATION = 12.0  # synthetic knots per second


class UnifiedFlight:
    def __init__(self, layout, limits=None):
        self.taxi = Taxi(layout, challenge=False)
        self.aircraft = self.taxi.aircraft
        self.history = FlightHistory(self.aircraft)
        self.guidance = None
        self.nav = Navigation(self)
        self.speed = 0.
        self.heading = self.aircraft.heading
        self.climb_rate = 0.
        self.target_altitude = None
        self.mode = "Ground"
        self.notice = ""
        self.parking_brake_override = None
        self.max_bank = 25.
        self.max_speed = 300.
        self.speed_rate = 2.
        self.takeoff_rate = TAKEOFF_ACCELERATION
        if limits:
            self.configure_limits(**limits)

    def limits(self):
        return {name:getattr(self,name) for name in ("max_bank","max_speed","speed_rate","takeoff_rate")}

    def configure_limits(self, max_bank, max_speed, speed_rate, takeoff_rate):
        for name,value,low,high in (("Maximum bank",max_bank,5,60),
                                    ("Maximum speed",max_speed,ROTATION_SPEED,700),
                                    ("Flight speed rate",speed_rate,.1,50),
                                    ("Takeoff acceleration",takeoff_rate,1,50)):
            if not math.isfinite(value) or not low<=value<=high:
                raise ValueError(f"{name} must be between {low:g} and {high:g}")
        self.max_bank,self.max_speed,self.speed_rate,self.takeoff_rate = max_bank,max_speed,speed_rate,takeoff_rate
        self.speed=min(self.speed,max_speed)
        if self.guidance:
            self.guidance.configure_limits(max_bank,max_speed,speed_rate)

    def new_guidance(self, aircraft):
        return Guidance(aircraft,max_bank=self.max_bank,max_speed=self.max_speed,speed_rate=self.speed_rate)

    @property
    def altitude(self):
        return self.target_altitude

    @property
    def bank(self):
        return 0.

    def snapshot(self):
        return (self.heading,self.speed,self.climb_rate,self.target_altitude)

    def update_mode(self):
        a = self.aircraft
        if a.altitude > a.field_elevation:
            self.mode = "Flight"
        elif a.airport.on_runway(a.latitude, a.longitude):
            if self.mode == "Ground":
                self.speed = 0.
                self.heading = a.heading
                for start,end,width,_,_ in a.airport.runways:
                    point = a.airport.xy(a.latitude,a.longitude)
                    if math.dist(point,project(point,start,end)) <= width/2:
                        headings = (bearing(start,end),bearing(end,start))
                        self.heading = min(headings,key=lambda h:abs(heading_error(h,a.heading)))
                        break
                self.climb_rate = 0.
                self.target_altitude = None
            self.mode = "Runway"
        else:
            self.mode = "Ground"
            self.heading = a.heading

    def select(self, name, value):
        limits = {"speed": (0,self.max_speed), "heading": (0,360), "climb_rate": (-3000,3000),
                  "target_altitude": (self.aircraft.field_elevation,60000)}
        low,high = limits[name]
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"Choose a value between {low:g} and {high:g}")
        if name == "speed" and self.mode == "Flight":
            value = max(40.,value)
        if self.nav.active and (name == "heading" or (self.nav.approach and name != "speed")):
            self.nav.disconnect()
        setattr(self,name,value)
        if self.guidance:
            self.guidance.select("altitude" if name == "target_altitude" else name,value)
            self.sync_targets()
        elif name == "climb_rate" and value <= 0:
            self.target_altitude = None

    def sync_targets(self):
        g = self.guidance
        self.heading, self.speed = g.heading, g.speed
        self.climb_rate, self.target_altitude = g.climb_rate, g.altitude

    def sync_taxi(self):
        a = self.aircraft
        t = self.taxi
        t.x,t.y = t.layout.xy(a.latitude,a.longitude)
        t.heading = a.heading
        t.velocity = a.speed*KNOT

    def arrive_at(self, layout):
        """Change local airport geometry while retaining the airborne aircraft."""
        a = self.aircraft
        if self.mode != "Flight" or a.altitude <= layout.elevation:
            return
        replacement = Taxi(layout, challenge=False)
        replacement.aircraft = a
        a.layout = layout
        a.icao = layout.icao
        a.field_elevation = layout.elevation
        self.taxi = replacement
        self.sync_taxi()

    def set_configuration(self,name,value):
        a = self.aircraft
        value = bool(value)
        if name == "engine_running":
            if not value and self.mode == "Flight":
                raise ValueError("Engine shutdown is available on the ground.")
            a.engine_running=value
            if not value and self.mode=="Runway":
                self.speed=0.
                self.climb_rate=0.
        elif name == "gear_down":
            a.gear_down=value
        elif name == "parking_brake":
            self.parking_brake_override=value
            a.parking_brake=value
            if value and a.altitude==a.field_elevation:
                a.speed=0.
                self.taxi.velocity=0.
                self.speed=0.
        else:
            raise ValueError("Unknown aircraft control")

    def reset_ground_controls(self):
        self.nav.disconnect("")
        self.speed = self.climb_rate = 0.
        self.target_altitude = None
        self.aircraft.altitude = self.aircraft.field_elevation
        self.aircraft.climb_rate = 0.
        self.guidance = None
        self.parking_brake_override=None
        self.mode = "Ground"
        self.update_mode()

    def restart(self):
        self.taxi.restart()
        self.reset_ground_controls()
        self.history.reset(self.aircraft)

    def reposition(self, x,y,tolerance):
        if self.taxi.reposition(x,y,tolerance):
            self.reset_ground_controls()
            self.history.relocate(self.aircraft)
            return True
        return False

    def advance(self, seconds, forward=False, left=False, right=False):
        if not math.isfinite(seconds) or seconds<0:
            raise ValueError("Expected finite nonnegative elapsed time")
        while seconds>1e-9:
            until_sample = self.history.interval - (self.history.seconds - self.history.last_sample_time)
            step=min(.1,seconds, max(1e-8, until_sample))
            was_moving = self.aircraft.speed > 0 or self.aircraft.climb_rate != 0
            self._advance(step,forward,left,right)
            if self.parking_brake_override is not None:
                self.aircraft.parking_brake=self.parking_brake_override
            self.history.advance(step,self.aircraft)
            if was_moving and self.aircraft.speed == 0 and self.aircraft.climb_rate == 0:
                self.history.record(self.aircraft)
            seconds-=step

    def _advance(self, seconds, forward, left, right):
        self.update_mode()
        a = self.aircraft
        t = self.taxi
        if self.mode == "Flight":
            if self.nav.active:
                self.nav.update()
            self.guidance.advance(seconds)
            self.sync_targets()
            self.sync_taxi()
            if self.guidance.ground_contact:
                if self.nav.gs:
                    self.heading = self.nav.approach.course
                    self.parking_brake_override = None
                    a.parking_brake = False
                self.nav.disconnect("")
                self.guidance = None
                self.speed = 0.
                self.climb_rate = 0.
                self.target_altitude = None
                self.mode = "Runway" if a.airport.on_runway(a.latitude,a.longitude) else "Ground"
                self.notice = "Touchdown · braking"
            return
        if self.parking_brake_override is True:
            a.speed=0.
            t.velocity=0.
            a.parking_brake=True
            return
        if self.mode == "Runway":
            if not a.engine_running:
                self.speed = 0.
                self.climb_rate = 0.
            # On the runway heading selection steers at low speed; once rolling fast,
            # a straight takeoff roll continues until rotation.
            error = heading_error(self.heading,a.heading)
            if a.speed < 20:
                a.heading = (a.heading + max(-30*seconds,min(30*seconds,error)))%360
            target = 0. if self.speed >= ROTATION_SPEED and abs(error)>5 and a.speed<20 else self.speed
            a.speed += max(-BRAKING_RATE*seconds,min(self.takeoff_rate*seconds,target-a.speed))
            a.parking_brake = a.speed == 0
            a.advance(seconds)
            self.sync_taxi()
            if not a.airport.on_runway(a.latitude,a.longitude):
                self.speed = 0.
                self.climb_rate = 0.
                self.mode = "Ground"
                self.notice = "Runway exited · braking"
            elif a.speed >= ROTATION_SPEED and self.climb_rate > 0:
                a.altitude += max(.01,self.climb_rate*seconds/60)
                a.climb_rate = self.climb_rate
                self.guidance = self.new_guidance(a)
                self.guidance.select("heading",self.heading)
                self.guidance.select("speed",max(ROTATION_SPEED,self.speed))
                if self.target_altitude is not None and self.target_altitude > a.altitude:
                    self.guidance.select("altitude",self.target_altitude)
                self.guidance.select("climb_rate",self.climb_rate)
                self.mode = "Flight"
                self.notice = "Airborne"
            return
        if a.speed > MAX_TAXI_SPEED:
            a.speed = max(MAX_TAXI_SPEED,a.speed-7*seconds)
            a.parking_brake = False
            a.advance(seconds)
            self.sync_taxi()
        else:
            t.advance(seconds,forward and a.engine_running,left,right)
        self.update_mode()
