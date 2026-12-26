import unittest
from dataclasses import replace

from vectorbench.taxidata import _fallback
from vectorbench.unified import UnifiedFlight
from vectorbench.history import FlightSample
from vectorbench.profile import clip_samples


class FlightHistoryTests(unittest.TestCase):
    def test_stationary_interval_and_resume(self):
        flight = UnifiedFlight(_fallback())
        flight.advance(3600)
        self.assertEqual(flight.history.distance_nm, 0)
        self.assertEqual(len(flight.history.samples), 1)
        flight.advance(2, True)
        self.assertAlmostEqual(flight.history.samples[1].seconds, 3600, places=5)
        self.assertNotEqual(flight.history.samples[-1].latitude, flight.history.samples[0].latitude)

    def test_clip_interpolates_without_crossing_relocation(self):
        points = [FlightSample(0, 0, 0, 100, 0, 0), FlightSample(300, 0, 0, 1100, 0, 10)]
        clipped = clip_samples(points, 2, 8)
        self.assertEqual([(p.distance_nm, p.altitude) for p in clipped], [(2, 300), (8, 900)])
        self.assertEqual(clip_samples([points[0], replace(points[1], segment=1)], 2, 8), [])
    def airborne(self):
        flight = UnifiedFlight(_fallback())
        a = flight.aircraft
        a.altitude = 2500
        a.speed = 120
        flight.guidance = flight.new_guidance(a)
        flight.update_mode()
        flight.history.reset(a)
        return flight

    def test_long_flight_rate_independence_and_altitude_history(self):
        normal, fast = self.airborne(), self.airborne()
        for flight, step in ((normal, 1), (fast, 8)):
            flight.select("climb_rate", 600)
            for _ in range(80//step):
                flight.advance(step)
            flight.select("climb_rate", 0)
            for _ in range(640//step):
                flight.advance(step)
            flight.select("climb_rate", -600)
            for _ in range(80//step):
                flight.advance(step)
            samples = flight.history.samples
            self.assertGreater(len(samples), 600)
            self.assertEqual(samples[0].altitude, 2500)
            self.assertGreater(samples[80].altitude, 3200)
            self.assertAlmostEqual(samples[200].altitude, samples[700].altitude)
            self.assertLess(samples[-1].altitude, samples[700].altitude)
            self.assertAlmostEqual(flight.history.seconds, 800)
            self.assertAlmostEqual(flight.history.distance_nm, 120*800/3600, places=5)
            self.assertAlmostEqual(flight.history.latest.altitude, flight.aircraft.altitude)
        for first, second in zip(normal.history.samples, fast.history.samples):
            self.assertAlmostEqual(first.seconds, second.seconds, places=5)
            self.assertAlmostEqual(first.altitude, second.altitude, places=4)
            self.assertAlmostEqual(first.latitude, second.latitude, places=5)
            self.assertAlmostEqual(first.longitude, second.longitude, places=5)

    def test_relocation_preserves_prior_segment_and_restart_clears(self):
        flight = UnifiedFlight(_fallback())
        flight.advance(2.3, True)
        previous = flight.history.latest
        start = flight.aircraft.airport.runways[0][0]
        self.assertTrue(flight.reposition(*start, 30))
        self.assertIn(previous, flight.history.samples)
        self.assertGreater(previous.distance_nm, 0)
        self.assertEqual(flight.history.distance_nm, previous.distance_nm)
        self.assertEqual(flight.history.latest.segment, previous.segment+1)
        self.assertEqual(flight.history.latest.seconds, previous.seconds)
        flight.advance(0)
        self.assertEqual(flight.history.latest.seconds, previous.seconds)
        flight.restart()
        self.assertEqual(len(flight.history.samples), 1)
        self.assertEqual(flight.history.seconds, 0)
        self.assertEqual(flight.history.distance_nm, 0)

    def test_airport_handoff_keeps_same_history_and_segment(self):
        flight = self.airborne()
        flight.advance(3)
        history = flight.history
        before = history.points()[:]
        destination = replace(_fallback(), icao="TEST", elevation=100)
        flight.arrive_at(destination)
        flight.advance(3)
        self.assertEqual(flight.aircraft.icao, "TEST")
        self.assertIs(flight.history, history)
        self.assertEqual(history.samples[:len(before)], before)
        self.assertEqual({p.segment for p in history.points()}, {0})


if __name__ == "__main__":
    unittest.main()
