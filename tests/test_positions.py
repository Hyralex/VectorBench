import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vectorbench.navigation import runways
from vectorbench.positions import DISTANCES, approach_position, load_position, save_position
from vectorbench.taxidata import _fallback
from vectorbench.unified import UnifiedFlight


class PositionTests(unittest.TestCase):
    def setUp(self):
        self.layout = _fallback()
        self.model = UnifiedFlight(self.layout)
        self.layouts = {self.layout.icao: self.layout}
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "position.json"

    def load(self):
        return load_position(self.path, self.layouts, self.model.limits())

    def test_parked_and_moving_taxi(self):
        self.model.set_configuration("parking_brake", True)
        save_position(self.path, self.model)
        parked = self.load()
        parked.advance(1, True)
        self.assertEqual(parked.aircraft.speed, 0)
        parked.set_configuration("parking_brake", False)
        parked.advance(2, True)
        save_position(self.path, parked)
        moving = self.load()
        self.assertGreater(moving.aircraft.speed, 0)
        self.assertIs(moving.aircraft, moving.taxi.aircraft)
        self.assertEqual(parked.aircraft, moving.aircraft)
        for model in (parked, moving):
            model.advance(1, True)
        self.assertAlmostEqual(moving.aircraft.latitude, parked.aircraft.latitude)
        self.assertAlmostEqual(moving.aircraft.longitude, parked.aircraft.longitude)

    def test_each_final_and_airborne_restore(self):
        self.model.aircraft.com1 = 123.45
        self.model.aircraft.squawk = "4321"
        approaches = runways(self.layout)
        self.assertGreaterEqual(len(approaches), 2)
        for label, approach in approaches.items():
            for distance in DISTANCES:
                with self.subTest(label=label, distance=distance):
                    flight = approach_position(self.model, self.layout, label, distance)
                    along, cross, vertical = approach.deviation(flight.aircraft)
                    self.assertAlmostEqual(along, distance)
                    self.assertAlmostEqual(cross, 0)
                    self.assertAlmostEqual(vertical, -100)
                    self.assertEqual(flight.mode, "Flight")
                    flight.select("climb_rate", -400)
                    flight.advance(2)
                    save_position(self.path, flight)
                    restored = self.load()
                    self.assertIs(restored.aircraft, restored.guidance.aircraft)
                    self.assertEqual(restored.aircraft, flight.aircraft)
                    self.assertEqual(restored.aircraft.com1, 123.45)
                    self.assertEqual(restored.aircraft.squawk, "4321")
                    restored.advance(1)
                    self.assertLess(restored.aircraft.altitude, flight.aircraft.altitude)
        self.assertEqual(self.model.mode, "Ground")

    def test_rejects_bad_state_and_missing_layout(self):
        save_position(self.path, self.model)
        data = json.loads(self.path.read_text())
        for name, value in (("latitude", 91), ("icao", "XXXX"), ("heading", float("nan")),
                            ("engine_running", "yes"), ("speed", True), ("squawk", "9800")):
            with self.subTest(name=name):
                invalid = dict(data, aircraft={**data["aircraft"], name: value})
                self.path.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    self.load()
