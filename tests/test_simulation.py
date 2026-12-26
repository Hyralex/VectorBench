import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from vectorbench.aircraft import Aircraft
from vectorbench.exercises import FINAL, TAXI, ground_route
from vectorbench.scenarios import Scenario
from vectorbench.simulation import Simulation

EXAMPLE = Path(__file__).resolve().parents[1] / "guided.json"


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.sim = Simulation(Aircraft(), clock=lambda: self.now)

    def step(self, seconds):
        self.now += seconds
        self.sim.tick()

    def test_manual_reset_after_script(self):
        s = self.sim
        s.load_exercise(FINAL)
        s.toggle()
        self.step(45)
        a = replace(s.aircraft)
        s.leave_exercise()
        s.toggle()
        self.step(1)
        s.reset()
        self.assertEqual(s.aircraft, a)
        self.assertEqual(s.mode, "Direct")
        self.assertFalse(s.motion.running)
        self.assertEqual(s.loaded_preset, "Manual")

    def test_runway_intervention_preserves_client_and_original_reset(self):
        s = self.sim
        s.load_exercise(TAXI)
        s.toggle()
        self.step(15)
        s.stop_ground()
        self.step(60)
        self.assertEqual(s.exercise.elapsed, 15)
        s.command("com1", 120.2)
        s.resume_ground()
        self.step(55)
        s.intervene(ground_route(s.aircraft, False))
        self.step(60)
        self.assertEqual(s.aircraft.com1, 120.2)
        self.assertEqual(s.aircraft.values()["ON ANY RUNWAY"], 1)
        s.toggle()
        self.assertEqual(s.aircraft, TAXI.state(0))
        self.assertTrue(s.exercise.running)

    def test_guided_takeover_and_hold(self):
        s = self.sim
        s.load_exercise(FINAL)
        s.toggle()
        self.step(60)
        state = replace(s.aircraft)
        s.engage()
        self.assertEqual(s.aircraft, state)
        self.assertTrue(s.motion.running)
        s.select("heading", 50)
        self.step(3)
        s.toggle()
        held = replace(s.aircraft)
        self.step(60)
        self.assertEqual(s.aircraft, held)
        self.assertNotEqual(state, held)
        s.direct()
        self.assertEqual(s.aircraft, held)

    def test_saved_exercise_and_guidance(self):
        s = self.sim
        s.load_exercise(FINAL)
        s.toggle()
        self.step(20)
        s.set_traffic(True)
        for guided in (False, True):
            if guided:
                s.engage()
                s.select("heading", 270)
                s.select("altitude", 5000)
            self.step(3)
            state = replace(s.aircraft)
            target = replace(s.diagnostics.traffic)
            bank = s.guidance.bank if guided else None
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "saved.json"
                Scenario.capture(s).save(path)
                self.step(20)
                Scenario.read(path).load(s, "Saved")
            self.assertFalse(s.motion.running)
            self.assertEqual(state, s.aircraft)
            self.assertEqual(target, s.diagnostics.traffic)
            if guided:
                self.assertEqual(s.guidance.bank, bank)
            else:
                self.assertEqual(s.exercise.elapsed, 23)
            s.toggle()
            self.step(2)
            self.assertNotEqual(state, s.aircraft)
            s.reset()
            self.assertEqual(state, s.aircraft)
            s.toggle()

    def test_timed_regression_at_all_rates(self):
        scenario = Scenario.read(EXAMPLE)
        self.assertTrue(scenario.report()["passed"])
        states = []
        for rate in (1, 2, 4):
            scenario.load(self.sim, "Example")
            self.sim.motion.set_rate(rate)
            self.sim.toggle()
            for _ in range(180):
                self.step(1 / rate)
            states.append(replace(self.sim.aircraft))
        self.assertEqual(states[0], states[1])
        self.assertEqual(states[1], states[2])
        scenario.data["expect"]["heading"] = 270
        self.assertFalse(scenario.report()["passed"])

    def test_bad_events_rejected_and_live_intervention_safe(self):
        scenario = Scenario.read(EXAMPLE)
        scenario.data["events"].append(dict(at=30, action="heading", value=100))
        scenario.load(self.sim, "Test")
        self.sim.toggle()
        self.step(20)
        self.sim.direct()
        self.step(30)
        self.assertIn("Skipped heading", self.sim.notice)
        scenario.data["events"][1]["value"] = -100
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.json"
            path.write_text(json.dumps(scenario.data))
            with self.assertRaises(ValueError):
                Scenario.read(path)
