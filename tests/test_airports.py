import json
import math
import struct
import unittest
from dataclasses import asdict

from vectorbench.airport import PACKS, airport_list, facility_data
from vectorbench.exercises import (FINAL_TIME, NM, EXERCISES, ExerciseClock, exercise_from_dict,
                                   exercises_for, ground_route)


class AirportPackTests(unittest.TestCase):
    def test_facilities_and_runway_edges(self):
        for pack in PACKS.values():
            with self.subTest(airport=pack.icao):
                ident, region, lat, lon, elevation = struct.unpack("<6s3sddd", airport_list(pack))
                self.assertEqual(ident.rstrip(b"\0").decode(), pack.icao)
                self.assertEqual((lat, lon), (pack.lat, pack.lon))
                self.assertAlmostEqual(elevation / .3048, pack.elevation)
                definition = ["OPEN AIRPORT", "ICAO", "OPEN RUNWAY", "HEADING", "LENGTH", "WIDTH",
                              "PRIMARY_NUMBER", "SECONDARY_NUMBER", "CLOSE RUNWAY", "CLOSE AIRPORT"]
                airport, runway = facility_data(1, definition, pack)
                self.assertEqual(airport[28:].rstrip(b"\0").decode(), pack.icao)
                self.assertEqual(struct.unpack_from("<3f2i", runway, 28),
                                 ((pack.heading + 180) % 360, pack.length, pack.width,
                                  int(pack.reciprocal[:2]), int(pack.runway[:2])))
                _, landing, _ = exercises_for(pack).values()
                a = landing.state(FINAL_TIME)
                self.assertEqual(a.values()["ON ANY RUNWAY"], 1)
                self.assertEqual(a.values()["COM ACTIVE FREQ IDENT:1"], pack.icao)
                for sign in (-1, 1):
                    for margin, inside in ((0, 1), (.01, 0)):
                        a.latitude, a.longitude = pack.coordinates(sign * (pack.length / 2 + margin), pack.width / 2)
                        self.assertEqual(a.values()["ON ANY RUNWAY"], inside)

    def test_intermediate_positions_agree_with_telemetry(self):
        for pack in PACKS.values():
            for script in exercises_for(pack).values():
                with self.subTest(pack=pack.icao, name=script.name):
                    self.assertEqual(exercise_from_dict(json.loads(json.dumps(asdict(script)))), script)
                    for start, finish in zip(script.waypoints, script.waypoints[1:]):
                        a = script.state(start.seconds)
                        b = script.state((start.seconds + finish.seconds) / 2)
                        duration = (finish.seconds - start.seconds) / 2
                        x, y = pack.local_position(a.latitude, a.longitude)
                        u, v = pack.local_position(b.latitude, b.longitude)
                        self.assertAlmostEqual(math.hypot(u-x, v-y) * 3600 / NM / duration, a.speed, delta=.051)
                        self.assertAlmostEqual((b.altitude-a.altitude) * 60 / duration, a.climb_rate)
                        if a.speed:
                            bearing = pack.heading + math.degrees(math.atan2(v-y, u-x))
                            self.assertAlmostEqual((bearing-a.heading+180) % 360 - 180, 0, places=6)

    def test_entry_and_exit(self):
        for pack in PACKS.values():
            taxi, landing, _ = exercises_for(pack).values()
            a = taxi.state(70)
            for exiting in (False, True):
                route = ground_route(a, exiting)
                initial = route.state(0)
                self.assertAlmostEqual(a.latitude, initial.latitude)
                self.assertAlmostEqual(a.longitude, initial.longitude)
                clock = ExerciseClock(route, a)
                clock.running = True
                clock.advance(300)
                self.assertTrue(clock.complete and a.parking_brake)
                self.assertEqual(a.values()["ON ANY RUNWAY"], int(not exiting))
            rollout = ground_route(landing.state(270), True)
            self.assertEqual(rollout.waypoints[-1].along, 0)
            with self.assertRaises(ValueError):
                ground_route(landing.state(100), True)

    def test_reject_inconsistent_saved_route(self):
        for field, value in (("speed", 300), ("seconds", 0), ("agl", -1), ("right", math.nan)):
            data = asdict(next(iter(EXERCISES.values())))
            data["waypoints"][1][field] = value
            with self.assertRaises(ValueError):
                exercise_from_dict(data)
