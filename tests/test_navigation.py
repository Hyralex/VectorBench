import unittest
from dataclasses import replace

from vectorbench.flightplan import Fix, FlightPlan
from vectorbench.navigation import runways
from vectorbench.taxidata import _fallback
from vectorbench.unified import UnifiedFlight


def airborne(lat, lon, altitude, heading):
    model = UnifiedFlight(_fallback())
    a = model.aircraft
    a.latitude, a.longitude, a.altitude, a.heading = lat, lon, altitude, heading
    a.speed = 110
    a.parking_brake = False
    model.guidance = model.new_guidance(a)
    model.sync_targets()
    model.update_mode()
    model.history.reset(a)
    return model


class NavigationTests(unittest.TestCase):
    def test_faster_approach_can_finish_flare_and_stop(self):
        app = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = app.position(5)
        model = airborne(lat, lon, altitude - 100, app.course)
        model.nav.arm(app)
        model.select("speed", 130)
        model.advance(200)
        self.assertEqual(model.mode, "Runway")
        self.assertEqual(model.aircraft.speed, 0)
        self.assertEqual(model.aircraft.altitude, app.layout.elevation)
    def test_past_leg_does_not_claim_arrival(self):
        model = airborne(.2, 0, 2500, 180)
        plan = FlightPlan("FROM", "DEST", (Fix("A", 0, 0), Fix("B", .1, 0)))
        model.nav.engage(plan, 1)
        model.advance(1)
        self.assertTrue(model.nav.active)
        self.assertAlmostEqual(model.guidance.heading, 180)

    def test_lower_destination_applies_before_descent(self):
        app = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = app.position(10)
        model = airborne(lat, lon, altitude - 100, app.course)
        model.arrive_at(replace(app.layout, icao="HIGH", elevation=1800))
        model.nav.arm(app)
        self.assertIs(model.aircraft.layout, app.layout)
        model.advance(270)
        self.assertTrue(model.nav.gs)
        self.assertLess(model.aircraft.altitude, 1800)

    def test_ground_reset_clears_selected_targets(self):
        for restart in (True, False):
            model = airborne(0, 0, 2500, 0)
            model.select("target_altitude", 4000)
            if restart:
                model.restart()
            else:
                self.assertTrue(model.reposition(*model.taxi.origin[0], 30))
            self.assertIsNone(model.target_altitude)
            self.assertEqual(model.speed, 0)
            self.assertEqual(model.climb_rate, 0)

    def test_offset_intercept_turn_and_sequence(self):
        plan = FlightPlan("FROM", "DEST", (Fix("A", 0, 0), Fix("B", .1, 0), Fix("C", .1, .1)))
        for step in (1, 8):
            model = airborne(0, .01, 2500, 0)
            model.nav.engage(plan, 1)
            for _ in range(120 // step):
                model.advance(step)
            self.assertLess(abs(model.aircraft.longitude), .001)
            model.advance(300)
            self.assertIsNone(model.nav.index)
            self.assertIn("complete", model.nav.status)
            self.assertAlmostEqual(model.aircraft.latitude, .1, places=3)
            self.assertEqual(model.aircraft.altitude, 2500)

    def test_override_gap_direct_and_restart(self):
        plan = FlightPlan("FROM", "DEST", (Fix("A", 0, 0), Fix("B", .01, 0),
                                            Fix("GAP", None, None), Fix("C", .1, .1)))
        model = airborne(0, 0, 2500, 0)
        model.nav.engage(plan, 1)
        model.select("heading", 315)
        self.assertFalse(model.nav.active)
        self.assertEqual(model.guidance.heading, 315)
        model.nav.engage(plan, 1)
        model.advance(25)
        self.assertIn("gap", model.nav.status)
        with self.assertRaises(ValueError):
            model.nav.engage(plan, 3)
        model.nav.engage(plan, 3, direct=True)
        model.advance(10)
        self.assertGreater(model.aircraft.heading, 10)
        model.restart()
        self.assertFalse(model.nav.active)

    def test_approach_capture_flare_and_rollout(self):
        for approach in runways(_fallback()).values():
            lat, lon, altitude = approach.position(10)
            model = airborne(lat, lon, altitude - 100, approach.course)
            model.aircraft.gear_down = False
            model.select("speed", 150)
            model.nav.arm(approach)
            self.assertEqual(model.speed, 110)
            model.advance(20)
            self.assertTrue(model.nav.loc and model.nav.gs)
            self.assertTrue(model.aircraft.gear_down)
            self.assertGreaterEqual(model.aircraft.flaps, 2)
            model.advance(260)
            distance, lateral, vertical = approach.deviation(model.aircraft)
            self.assertLess(abs(lateral), .02)
            self.assertLess(abs(vertical), 10)
            model.advance(48)
            self.assertTrue(model.nav.gs)
            self.assertLess(model.aircraft.altitude - approach.layout.elevation, 50)
            model.advance(4)
            self.assertIn("Flare", model.nav.status)
            self.assertGreater(model.aircraft.climb_rate, -550)
            model.advance(6)
            self.assertFalse(model.nav.active)
            self.assertEqual(model.mode, "Runway")
            self.assertTrue(0 < model.aircraft.speed < 110)
            model.advance(20)
            self.assertEqual(model.mode, "Runway")
            self.assertEqual(model.aircraft.speed, 0)
            self.assertEqual(model.aircraft.altitude, approach.layout.elevation)

    def test_short_runway_go_around_and_manual_override(self):
        app = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = app.position(3)
        model = airborne(lat, lon, altitude - 100, app.course)
        model.nav.arm(replace(app, length=500))
        model.advance(100)
        self.assertFalse(model.nav.active)
        self.assertIn("Go-around", model.nav.status)
        self.assertGreater(model.aircraft.climb_rate, 0)
        model = airborne(lat, lon, altitude - 100, app.course)
        model.nav.arm(app)
        model.advance(86)
        self.assertTrue(model.nav.gs)
        model.select("climb_rate", 800)
        model.advance(25)
        self.assertFalse(model.nav.active)
        self.assertEqual(model.aircraft.climb_rate, 800)

    def test_misaligned_on_short_final_goes_around(self):
        app = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = app.position(3)
        model = airborne(lat, lon, altitude - 100, app.course)
        model.nav.arm(app)
        model.advance(86)
        self.assertTrue(model.nav.gs)
        model.aircraft.heading = (app.course + 10) % 360
        model.advance(10)
        self.assertIn("Go-around", model.nav.status)
        self.assertGreater(model.aircraft.climb_rate, 0)

    def test_above_glideslope_and_reverse_course(self):
        approach = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = approach.position(5)
        model = airborne(lat, lon, altitude + 100, approach.course)
        model.nav.arm(approach)
        model.advance(15)
        self.assertTrue(model.nav.loc)
        self.assertFalse(model.nav.gs)
        model.guidance.select("climb_rate", -1800)
        model.advance(25)
        self.assertLess(approach.deviation(model.aircraft)[2], 0)
        self.assertFalse(model.nav.gs)
        model.select("climb_rate", 500)
        self.assertFalse(model.nav.active)
        model.aircraft.heading = (approach.course + 180) % 360
        with self.assertRaises(ValueError):
            model.nav.arm(approach)

    def test_offset_loc_intercept_and_auto_landing(self):
        app = next(iter(runways(_fallback()).values()))
        lat, lon, altitude = app.position(10)
        model = airborne(lat, lon + .008, altitude - 900, app.course)
        model.nav.arm(app)
        model.advance(120)
        self.assertTrue(model.nav.gs)
        self.assertLess(abs(app.deviation(model.aircraft)[1]), .04)
        model.advance(240)
        self.assertFalse(model.nav.active)
        self.assertEqual(model.mode, "Runway")
        self.assertEqual(model.aircraft.speed, 0)
        self.assertEqual(model.aircraft.altitude, app.layout.elevation)
