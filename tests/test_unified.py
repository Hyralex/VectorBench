import unittest
from vectorbench.unified import UnifiedFlight
from vectorbench.taxidata import _fallback
from vectorbench.taxi import bearing

class UnifiedTests(unittest.TestCase):
    def test_continuous_taxi_takeoff_and_landing(self):
        m = UnifiedFlight(_fallback())
        a = m.aircraft
        a.com1 = 122.5
        start = a.latitude,a.longitude
        m.advance(2,True)
        self.assertNotEqual(start,(a.latitude,a.longitude))
        self.assertEqual(m.mode,"Ground")
        p,q,*_ = a.airport.runways[0]
        point = (p[0]*.9+q[0]*.1,p[1]*.9+q[1]*.1)
        self.assertTrue(m.reposition(*point,30))
        self.assertEqual(m.mode,"Runway")
        m.select("heading",bearing(p,q))
        m.select("speed",140)
        m.select("climb_rate",800)
        for i in range(600):
            m.advance(.1)
            if m.mode=="Flight":
                break
        self.assertEqual(m.mode,"Flight")
        self.assertIs(a,m.aircraft)
        self.assertGreaterEqual(a.speed,110)
        self.assertGreater(a.altitude,a.field_elevation)
        self.assertEqual(a.com1,122.5)
        m.advance(10)
        self.assertGreater(a.altitude,a.field_elevation+100)
        m.select("climb_rate",-800)
        for i in range(300):
            m.advance(.1)
            if m.mode!="Flight":
                break
        self.assertEqual(a.altitude,a.field_elevation)
        self.assertIs(a,m.aircraft)
        self.assertEqual(a.com1,122.5)

    def test_takeoff_requires_positive_vs(self):
        m=UnifiedFlight(_fallback())
        a=m.aircraft
        p,q,*_=a.airport.runways[0]
        m.reposition(*p,30)
        m.select("heading",bearing(p,q))
        m.select("speed",120)
        for _ in range(200):
            m.advance(.1)
        self.assertEqual(m.mode,"Runway")
        self.assertEqual(a.altitude,a.field_elevation)
        self.assertGreaterEqual(a.speed,110)

    def test_ground_heading_and_configured_takeoff(self):
        m=UnifiedFlight(_fallback())
        a=m.aircraft
        m.advance(1,False,True)
        self.assertEqual(m.heading,a.heading)
        p,q,*_=a.airport.runways[0]
        m.reposition(p[0]*.9+q[0]*.1,p[1]*.9+q[1]*.1,30)
        m.configure_limits(15,220,8,15)
        m.select("heading",bearing(p,q))
        m.select("speed",100)
        m.select("climb_rate",800)
        for _ in range(100):
            m.advance(.1)
        self.assertEqual(a.altitude,a.field_elevation)
        self.assertEqual(m.mode,"Runway")
        self.assertAlmostEqual(a.speed,100)
        m.select("speed",140)
        for _ in range(20):
            m.advance(.1)
            if m.mode=="Flight":
                break
        self.assertEqual(m.mode,"Flight")
        self.assertGreaterEqual(a.speed,110)
        self.assertEqual(m.guidance.max_bank,15)
        self.assertEqual(m.guidance.max_speed,220)
        self.assertEqual(m.guidance.speed_rate,8)
        m.select("speed",200)
        initial=a.speed
        m.advance(1)
        self.assertAlmostEqual(a.speed-initial,8)
        m.select("heading",(a.heading+90)%360)
        m.advance(4)
        self.assertLessEqual(abs(m.guidance.bank),15)
        with self.assertRaises(ValueError):
            m.select("speed",221)

    def test_immediate_aircraft_controls(self):
        m=UnifiedFlight(_fallback())
        a=m.aircraft
        m.set_configuration("gear_down",False)
        self.assertFalse(a.gear_down)
        m.set_configuration("engine_running",False)
        m.advance(3,True)
        self.assertEqual(a.speed,0)
        m.set_configuration("engine_running",True)
        m.advance(3,True)
        self.assertGreater(a.speed,0)
        m.set_configuration("parking_brake",True)
        self.assertTrue(a.parking_brake)
        point=a.latitude,a.longitude
        m.advance(4,True)
        self.assertEqual(a.speed,0)
        self.assertEqual((a.latitude,a.longitude),point)
        m.set_configuration("parking_brake",False)
        m.advance(2,True)
        self.assertGreater(a.speed,0)
        m.advance(3)
        self.assertEqual(a.speed,0)
        self.assertFalse(a.parking_brake)

    def test_scaled_runway_steps_respect_rotation_threshold(self):
        m=UnifiedFlight(_fallback())
        a=m.aircraft
        p,q,*_=a.airport.runways[0]
        m.reposition(p[0]*.9+q[0]*.1,p[1]*.9+q[1]*.1,30)
        m.select("heading",bearing(p,q))
        m.select("speed",140)
        m.select("climb_rate",800)
        m.advance(8)
        self.assertEqual(m.mode,"Runway")
        self.assertEqual(a.altitude,a.field_elevation)
        m.advance(8)
        self.assertEqual(m.mode,"Flight")
        self.assertGreater(a.altitude,a.field_elevation)
