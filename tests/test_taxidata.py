import json
import math
from pathlib import Path
import tempfile
import unittest

from vectorbench.airport import PACKS
from vectorbench.taxidata import catalog


def airport(icao="TEST"):
    return dict(
        icao=icao, name="Fixture", region="NZ", lat=-41, lon=174, elev_ft=80, magvar=340,
        frequencies=[dict(kind="ground", mhz=121.9, name="Fixture"), dict(kind="tower", mhz=139.95)],
        taxi_points=[dict(index=19, lat=-41.002, lon=174.001, kind="normal"),
                     dict(index=7, lat=-41.001, lon=174.001, kind="ils_hold_short_no_draw")],
        parking=[dict(index=7, lat=-41.003, lon=174.001, kind="gate_small", name="Stand B"),
                 dict(index=9, lat=-41.004, lon=174.001, kind="vehicle", name="Truck")],
        taxi_paths=[dict(kind="parking", start=19, end=7, width_m=12),
                    dict(kind="path", start=19, end=7, name="A", width_m=20),
                    dict(kind="vehicle", start=7, end=19), dict(kind="closed", start=7, end=19),
                    dict(kind="taxi", start=7, end=999), dict(kind="parking", start=19, end=9)],
        runways=[dict(lat=-41, lon=174, heading_true=90, length_m=1400, width_m=40,
                      primary=dict(number=9, designator="R"), secondary=dict(number=27, designator="L"))],
    )


class TaxiDataTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, data):
        path = self.folder / (data["icao"] + ".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_cached_layout_indexes_and_services(self):
        path = self.write(airport("KPAE"))
        before = path.read_bytes()
        original = PACKS.copy()
        layout = catalog(self.folder)["KPAE"]
        self.assertFalse(layout.synthetic)
        self.assertEqual(layout.name, "Fixture")
        self.assertEqual(layout.magvar, 20)
        self.assertEqual(layout.frequencies, ((5, 121.9, "Ground"),))
        self.assertEqual(len(layout.edges), 2)
        parking, route = layout.edges
        self.assertTrue(parking[3])
        self.assertEqual(layout.stands, [(*parking[1], "Stand B")])
        self.assertEqual(route[2:], (20, False, "A"))
        self.assertEqual(layout.stops, [route[1]])
        self.assertLess(route[1][1], route[0][1])
        self.assertGreater(parking[1][1], route[0][1])
        self.assertEqual(PACKS, original)
        self.assertEqual(path.read_bytes(), before)

    def test_projection_and_thresholds_across_date_line(self):
        self.write(dict(airport(), lon=179.999, runways=[dict(airport()["runways"][0], lon=179.999)]))
        layout = catalog(self.folder)["TEST"]
        a, b, width, primary, secondary = layout.runways[0]
        self.assertEqual((width, primary, secondary), (40, "09R", "27L"))
        self.assertAlmostEqual(a[0], -700)
        self.assertAlmostEqual(b[0], 700)
        self.assertLess(layout.coordinates(*b)[1], -179)
        for xy in (a, b, (0, 20), (700, -20)):
            coords = layout.coordinates(*xy)
            self.assertLess(math.dist(layout.xy(*coords), xy), 1e-6)
            self.assertTrue(layout.on_runway(*coords))
        for xy in ((0, 20.1), (-700.1, 0)):
            self.assertFalse(layout.on_runway(*layout.coordinates(*xy)))

    def test_fallback_and_invalid_entries(self):
        self.write(dict(airport("NONE"), taxi_paths=[]))
        self.write(dict(airport("PARK"), taxi_paths=airport()["taxi_paths"][:1]))
        self.write(dict(airport("NAN"), lat=math.nan))
        self.write(dict(airport("HIGH"), elev_ft=15001))
        self.write(dict(airport("LOW"), elev_ft=-1501))
        self.write(dict(airport("NAME"), name=7))
        self.write(dict(airport("EDGE"), taxi_paths=[dict(kind="path", start=19, end=7, name=42)]))
        (self.folder / "broken.json").write_text("{")
        layouts = catalog(self.folder)
        self.assertEqual(list(layouts), ["KPAE"])
        kpae = layouts["KPAE"]
        self.assertTrue(kpae.synthetic)
        self.assertEqual(len(kpae.stops), 3)
        self.assertEqual(kpae.runways[0][3:], ("16R", "34L"))
        self.assertTrue(kpae.on_runway(kpae.lat, kpae.lon))
        self.assertEqual(kpae.stands[0][:2], kpae.edges[0][1])
