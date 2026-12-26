import math
import struct
import unittest
from dataclasses import replace

from test_taxidata import airport
from vectorbench.taxidata import _layout
from vectorbench.taxi import Taxi
from vectorbench.protocol import Facilities


class ManualTaxiTests(unittest.TestCase):
    def setUp(self):
        self.layout = _layout(airport())
        self.t = Taxi(self.layout)

    def test_checkpoint_and_restart(self):
        t = self.t
        start = t.x, t.y
        self.assertEqual(t.heading, 0)
        self.assertGreater(math.dist(start, t.goal), 200)
        t.advance(16, True, False, False)
        self.assertEqual(t.score, 1)
        t.advance(3, False, False, False)
        self.assertTrue(t.aircraft.parking_brake)
        self.assertEqual(t.aircraft.speed, 0)
        t.new_goal()
        self.assertFalse(t.won)
        self.assertGreater(math.dist((t.x,t.y),t.goal),24)
        t.aircraft.apply(replace(t.aircraft, com1=120.2, squawk="4521"))
        t.restart()
        self.assertEqual((t.x, t.y), start)
        self.assertEqual(t.aircraft.com1, 120.2)
        self.assertEqual(t.score, 0)

    def test_turn_brake_and_hold(self):
        t = self.t
        t.advance(1, True, True, False)
        self.assertTrue(300 < t.heading < 360)
        self.assertLess(t.x, t.origin[1][0])
        self.assertFalse(t.aircraft.parking_brake)
        t.advance(1, True, False, True)
        self.assertTrue(0 < t.heading < 25)
        self.assertAlmostEqual(t.velocity, 7)
        t.advance(1.1, False, False, False)
        self.assertEqual(t.velocity, 0)
        state = replace(t.aircraft)
        t.advance(60, False, False, False)
        self.assertEqual(state, t.aircraft)

    def test_taxi_speed_limit(self):
        t=self.t
        t.advance(15,True,False,False)
        self.assertAlmostEqual(t.aircraft.speed,30)
        t.advance(3,False,False,False)
        self.assertEqual(t.aircraft.speed,0)

    def test_pick_and_runway_telemetry(self):
        t = self.t
        self.assertFalse(t.reposition(10000, 10000))
        self.assertTrue(t.reposition(300, 10))
        self.assertEqual(t.aircraft.values()["ON ANY RUNWAY"], 1)
        self.assertEqual(t.aircraft.values()["COM ACTIVE FREQ IDENT:1"], "TEST")
        self.assertEqual(t.aircraft.values()["PLANE HEADING DEGREES MAGNETIC"], (t.heading-20)%360)
        self.assertEqual(len(t.route), 1)

    def test_cache_is_authoritative_even_if_code_matches_synthetic_pack(self):
        layout = _layout(airport("KPAE"))
        f = Facilities()
        rows = list(f.replies(0x49, struct.pack("<2I", 0, 12), "KPAE", layout))
        self.assertEqual(struct.unpack_from("<6s3sddd", rows[0][1], 16)[2:4], (-41, 174))
        f.definitions[1] = ["OPEN AIRPORT", "ICAO", "CLOSE AIRPORT"]
        data = struct.pack("<2I16s4s", 1, 2, b"KPAE", b"")
        self.assertEqual(list(f.replies(0x46, data, "KPAE", layout)), [(29, struct.pack("<I", 2))])
