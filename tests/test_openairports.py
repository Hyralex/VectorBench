import tempfile
import unittest
from pathlib import Path
from vectorbench.openairports import AirportDB
from vectorbench.airport import open_records
from vectorbench.taxi import Taxi


class OpenDataTests(unittest.TestCase):
    def test_independent_catalog_and_cached_layout(self):
        with tempfile.TemporaryDirectory() as folder:
            db = AirportDB(cache=Path(folder)/"airports.sqlite")
            self.assertGreater(len(db.airports), 30000)
            self.assertEqual(db.nearest(-37.008,174.792), "NZAA")
            layout = db.download("NZAA")
            self.assertGreater(len(layout.edges), 100)
            self.assertTrue(layout.runways and layout.frequencies)
            taxi = Taxi(layout)
            taxi.advance(3, True, False, False)
            self.assertGreater(taxi.aircraft.speed, 0)
            records = open_records(layout)
            self.assertEqual(len(records["TAXI_PATH"]), len(layout.edges))
            self.assertEqual(len(records["RUNWAY"]), len(layout.runways))
            self.assertEqual(db.cached()["NZAA"].edges, layout.edges)
