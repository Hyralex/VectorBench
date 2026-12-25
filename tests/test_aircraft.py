import math
import unittest
from dataclasses import replace

from vectorbench.aircraft import Aircraft, MotionClock


class AircraftTests(unittest.TestCase):
    def test_motion_clock_hold_and_speed_changes(self):
        aircraft = Aircraft(latitude=0, longitude=0, speed=120, heading=90, climb_rate=600)
        now = 0
        motion = MotionClock(aircraft, clock=lambda: now)
        now = 10
        motion.set_running(True)
        now = 30
        motion.set_rate(2)
        now = 40
        motion.set_rate(4)
        now = 45
        motion.set_running(False)
        self.assertAlmostEqual(aircraft.altitude, 2600)
        self.assertAlmostEqual(math.radians(aircraft.longitude) * 3440.065, 2, places=5)
        held = replace(aircraft)
        now = 90
        motion.tick()
        self.assertEqual(aircraft, held)
        motion.set_running(True)
        now = 91
        motion.tick()
        self.assertAlmostEqual(aircraft.altitude, 2640)

    def test_motion(self):
        aircraft = Aircraft(latitude=0, longitude=0, speed=120, heading=90, climb_rate=600)
        aircraft.advance(60)
        self.assertAlmostEqual(aircraft.altitude, 2600)
        self.assertAlmostEqual(math.radians(aircraft.longitude) * 3440.065, 2, places=5)
        self.assertAlmostEqual(aircraft.latitude, 0, places=5)

    def test_landing_and_hold(self):
        aircraft = Aircraft(altitude=650, climb_rate=-600)
        aircraft.advance(10)
        self.assertEqual(aircraft.altitude, 600)
        self.assertEqual(aircraft.climb_rate, 0)
        self.assertEqual(aircraft.values()["SIM ON GROUND"], 1)
        parked = Aircraft.preset("Parked")
        initial = replace(parked)
        parked.advance(60)
        self.assertEqual(parked, initial)

    def test_transaction_and_radio(self):
        aircraft = Aircraft()
        initial = replace(aircraft)
        for candidate in (replace(aircraft, altitude=float("nan")), replace(aircraft, altitude=0),
                          replace(aircraft, squawk="1289"), replace(aircraft, latitude=91)):
            with self.assertRaises(ValueError):
                aircraft.apply(candidate)
            self.assertEqual(aircraft, initial)
        aircraft.apply(replace(aircraft, squawk="4321", com1=122.5, speed=75))
        self.assertEqual(aircraft.values()["TRANSPONDER CODE:1"], 0x4321)
        self.assertEqual(aircraft.values()["COM ACTIVE FREQUENCY:1"], 122.5)
        self.assertEqual(aircraft.values()["GROUND VELOCITY"], 75)
