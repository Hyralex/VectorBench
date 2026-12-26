import os
import unittest
from dataclasses import replace

from vectorbench.aircraft import Aircraft
from vectorbench.guidance import Guidance


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.a = Aircraft.preset("Cruise")
        self.g = Guidance(self.a)

    def test_nominal(self):
        a, g = self.a, self.g
        before = replace(a)
        for name, value in (("speed", 130), ("heading", 330), ("altitude", 5500), ("climb_rate", 800)):
            g.select(name, value)
        self.assertEqual(before, a)
        g.advance(10)
        self.assertEqual(a.speed, 130)
        self.assertGreater(a.latitude, before.latitude)
        self.assertLess(a.longitude, before.longitude)
        self.assertTrue(270 < a.heading < 330)
        self.assertEqual(a.climb_rate, 800)
        modes = set()
        for _ in range(155):
            g.advance(1)
            modes.add(g.vertical)
            self.assertLessEqual(a.heading, 330)
            self.assertLessEqual(a.altitude, 5500)
        self.assertEqual(modes, {"CLIMB", "ALT CAP", "ALT HOLD"})
        self.assertEqual((a.heading, a.altitude, a.climb_rate, g.bank), (330, 5500, 0, 0))

    def test_turns(self):
        a = Aircraft(heading=359)
        g = Guidance(a)
        g.select("heading", 1)
        g.advance(.2)
        self.assertGreater(g.bank, 0)
        g.advance(15)
        self.assertEqual(a.heading, 1)
        g.select("heading", 181)
        g.advance(1)
        self.assertAlmostEqual(g.bank, 8)
        g.select("heading", 350)
        g.advance(.5)
        self.assertAlmostEqual(g.bank, 4)
        self.assertLess(a.heading, 5)
        g.advance(30)
        self.assertEqual((g.bank, a.heading), (0, 350))
        g.select("heading", 360)
        self.assertEqual(g.heading, 0)

    def test_vertical_reversal_and_level(self):
        a, g = self.a, self.g
        g.select("altitude", 5500)
        g.advance(10)
        self.assertEqual(a.climb_rate, 700)
        g.select("altitude", 2500)
        g.advance(1)
        self.assertAlmostEqual(a.climb_rate, 400)
        g.select("climb_rate", -1000)
        g.advance(10)
        self.assertEqual(g.altitude, 2500)
        old = a.altitude
        g.select("climb_rate", 0)
        self.assertEqual(g.vertical, "LEVELING")
        g.advance(6)
        self.assertAlmostEqual(a.altitude, old - 27.78, places=1)
        self.assertEqual(a.altitude, g.altitude)
        g.select("climb_rate", -1000)
        self.assertIsNone(g.altitude)
        g.select("altitude", 2500)
        g.select("climb_rate", 500)
        self.assertIsNone(g.altitude)
        g.select("altitude", 2500)
        self.assertEqual(g.climb_rate, -500)
        g.advance(180)
        self.assertEqual((a.altitude, a.climb_rate), (2500, 0))

    def test_limits(self):
        for a in (Aircraft.preset("Parked"), Aircraft(engine_running=False),
                  Aircraft(speed=301), Aircraft(climb_rate=-3001)):
            with self.assertRaises(ValueError):
                Guidance(a)
        for name, value in (("heading", -1), ("altitude", 599), ("speed", 39),
                            ("climb_rate", 3001), ("speed", float("nan"))):
            old = self.g.snapshot()
            with self.assertRaises(ValueError):
                self.g.select(name, value)
            self.assertEqual(old, self.g.snapshot())
        a = Aircraft(altitude=59990, climb_rate=1000)
        g = Guidance(a)
        self.assertIsNone(g.altitude)
        g.advance(3)
        self.assertEqual((a.altitude, a.climb_rate), (60000, 0))
        a = Aircraft(altitude=610, climb_rate=-1000)
        g = Guidance(a)
        g.select("heading", 300)
        g.advance(2)
        self.assertTrue(g.ground_contact)
        self.assertEqual((g.bank, a.altitude, a.climb_rate, a.speed), (0, 600, 0, 110))

    def test_consistency_and_restore(self):
        outcomes = []
        for rate in (1, 2, 4):
            a = Aircraft.preset("Cruise")
            g = Guidance(a)
            g.select("heading", 60)
            g.select("altitude", 5500)
            g.select("speed", 150)
            for _ in range(400 // rate):
                g.advance(.05 * rate)
            other = replace(a)
            resumed = Guidance.restore(other, g.snapshot())
            g.advance(5)
            resumed.advance(5)
            self.assertEqual(a, other)
            self.assertEqual(g.snapshot(), resumed.snapshot())
            outcomes.append(a)
        for a in outcomes[1:]:
            for attr in ("altitude", "heading", "speed", "latitude", "longitude"):
                self.assertAlmostEqual(getattr(a, attr), getattr(outcomes[0], attr), places=5)


@unittest.skipUnless(os.getenv("VECTORBENCH_TEST_TK") == "1", "Requires a desktop session")
class DeckTests(unittest.TestCase):
    def test_inputs_and_layout(self):
        import tkinter as tk
        from tkinter import ttk
        from vectorbench.deck import Deck
        from vectorbench.simulation import Simulation

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("410x510")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("TButton", padding=(9, 6))
        panel = Simulation(Aircraft.preset("Cruise"))
        initial = replace(panel.aircraft)
        deck = Deck(root, panel)
        deck.pack(fill="both", expand=True)
        root.update()
        deck.render()
        self.assertIsNone(panel.guidance)
        deck.guide.invoke()
        g = panel.guidance
        for dpi in (96, 120):
            root.tk.call("tk", "scaling", dpi / 72)
            deck.render()
            root.update()
            self.assertLessEqual(deck.winfo_reqwidth(), 410)
            self.assertLessEqual(deck.winfo_reqheight(), 510)
        hdg = deck.controls["heading"]
        hdg.focus_force()
        root.update()
        hdg.event_generate("<Up>")
        self.assertEqual(g.heading, 271)
        hdg.event_generate("<Down>", state=1)
        self.assertEqual(g.heading, 261)
        hdg.event_generate("<MouseWheel>", delta=120, x=35, y=20)
        self.assertEqual(g.heading, 262)
        hdg.event_generate("<Button-1>", x=35, y=65)
        hdg.event_generate("<B1-Motion>", x=35, y=45)
        hdg.event_generate("<ButtonRelease-1>", x=35, y=45)
        self.assertEqual(g.heading, 267)
        hdg.edit(None)
        root.update()
        hdg.editor.delete(0, "end")
        hdg.editor.insert(0, "600")
        hdg.editor.event_generate("<Return>")
        self.assertEqual(g.heading, 267)
        self.assertTrue(deck.error)
        hdg.editor.event_generate("<Escape>")
        root.update()
        self.assertIsNone(hdg.editor)
        alt = deck.controls["altitude"]
        alt.event_generate("<Button-3>", x=15, y=35)
        root.update()
        self.assertEqual((alt.step, g.altitude), (1000, 3500))
        alt.event_generate("<Up>")
        self.assertEqual(g.altitude, 4000)
        alt.event_generate("<space>")
        self.assertEqual(alt.step, 100)
        vs = deck.controls["climb_rate"]
        vs.event_generate("<Button-1>", x=50, y=vs.winfo_height() - 107)
        self.assertEqual(g.climb_rate, 700)
        vs.event_generate("<B1-Motion>", x=50, y=58)
        vs.event_generate("<ButtonRelease-1>", x=50, y=58)
        self.assertEqual((g.climb_rate, g.altitude), (3000, 4000))
        deck.direct.invoke()
        deck.render()
        root.update()
        self.assertIsNone(panel.guidance)
        self.assertEqual(initial, panel.aircraft)
