import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from vectorbench.flightplan import fetch_simbrief, parse_simbrief


def dispatch():
    return {
        "origin": {"icao_code": "NZAA", "plan_rwy": "23L", "pos_lat": "-37", "pos_long": "174.7"},
        "destination": {"icao_code": "NZKT", "plan_rwy": "30", "pos_lat": "-35", "pos_long": "173.2"},
        "general": {"route": "DCT TEST DCT", "initial_altitude": "8000", "flight_number": "15"},
        "navlog": {"fix": {"ident": "TEST", "pos_lat": "-36", "pos_long": "174",
                           "time_total": "1350", "altitude_feet": "6000"}},
    }


class PlanTests(unittest.TestCase):
    def test_single_fix_and_endpoints(self):
        plan = parse_simbrief(dispatch())
        self.assertEqual([p.ident for p in plan.points], ["NZAA", "TEST", "NZKT"])
        self.assertEqual((plan.departure_runway, plan.arrival_runway), ("23L", "30"))
        self.assertEqual((plan.callsign, plan.cruise_ft), ("15", 8000))
        self.assertEqual((plan.points[1].seconds, plan.points[1].altitude), (1350, 6000))

    def test_no_duplicate_endpoints_or_silent_skips(self):
        data = dispatch()
        data["navlog"]["fix"] = [{"ident": "NZAA"}, data["navlog"]["fix"], {"ident": "MISSING"},
                                 {"ident": "NZKT", "pos_lat": -35, "pos_long": 173, "time_total": 1600}]
        plan = parse_simbrief(data)
        self.assertEqual([p.ident for p in plan.points], ["NZAA", "TEST", "MISSING", "NZKT"])
        self.assertFalse(plan.points[2].valid)
        self.assertEqual(plan.points[-1].seconds, 1600)
        del data["navlog"]
        self.assertFalse(parse_simbrief(data).points[1].valid)

    def test_bad_coordinates_and_malformed_input(self):
        for value in (999, "NaN", "north", True, []):
            data = dispatch()
            data["navlog"]["fix"]["pos_lat"] = value
            with self.assertRaises(ValueError):
                parse_simbrief(data)
        for data in ([], {}, {"fetch": {"status": "Error: No flight plan"}}, {"navlog": 12}):
            with self.assertRaises(ValueError):
                parse_simbrief(data)

    def test_airport_fallback_and_explicit_discontinuity(self):
        data = dispatch()
        del data["origin"]["pos_long"]
        data["navlog"]["fix"]["type"] = "discontinuity"
        plan = parse_simbrief(data, {"NZAA": ("Auckland", -37.0, 174.7, 23)})
        self.assertEqual((plan.points[0].longitude, plan.points[0].altitude), (174.7, 23))
        self.assertEqual(plan.points[0].seconds, 0)
        self.assertFalse(plan.points[1].valid)

    @patch("vectorbench.flightplan.urlopen")
    def test_fetch_by_id_or_username(self, open_url):
        for key, user in (("userid", "123"), ("username", "user & name")):
            open_url.return_value = io.BytesIO(json.dumps(dispatch()).encode())
            self.assertEqual(fetch_simbrief(user), parse_simbrief(dispatch()))
            query = urlsplit(open_url.call_args.args[0].full_url).query
            self.assertEqual(parse_qs(query), {key: [user], "json": ["1"]})
