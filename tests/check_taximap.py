"""Tk smoke test for the offline taxi chart. Run with PYTHONPATH=src."""

import math
import time
import tkinter as tk

from vectorbench.taxi import Taxi
from vectorbench.taxidata import catalog
from vectorbench.taximap import TaxiMap


def check():
    layouts = catalog()
    layout = layouts.get("NZAA") or next(iter(layouts.values()))
    taxi = Taxi(layout)
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    try:
        c = tk.Canvas(root, width=960, height=560)
        c.pack(fill="both", expand=True)
        picks = []
        chart = TaxiMap(c, lambda x, y: picks.append((x, y)))
        hud = c.create_text(20, 20, text="HUD", tags="hud")
        root.update()
        chart.draw(taxi)
        root.update()
        assert c.find_withtag("taxi-plane") and c.find_all()[-1] == hud
        if len(taxi.route) > 1:
            assert c.find_withtag("taxi-route") and c.find_withtag("taxi-goal")
        for start, end, width, primary, secondary in layout.runways:
            labels = [c.itemcget(item, "text") for item in c.find_withtag("runway") if c.type(item) == "text"]
            assert all(name in labels for name in (primary, secondary) if name)

        x, y = c.winfo_width() // 2, c.winfo_height() // 2
        c.event_generate("<Button-1>", x=x+31, y=y-62)
        assert math.dist(picks[-1], (taxi.x+20, taxi.y-40)) < 1.e-6
        old_zoom = chart.zoom
        c.event_generate("<MouseWheel>", delta=120)
        assert chart.zoom > old_zoom
        chart.zoom_by(1000)
        assert chart.zoom == 5
        chart.zoom_by(.0001)
        assert chart.zoom == .11
        chart.draw(taxi)
        taxi.heading = 90
        chart.draw(taxi)
        nose_x, nose_y = c.coords("taxi-plane")[:2]
        assert nose_x > x and abs(nose_y-y) < .01
        taxi.heading = 0
        chart.draw(taxi)
        nose_x, nose_y = c.coords("taxi-plane")[:2]
        assert abs(nose_x-x) < .01 and nose_y < y

        root.geometry("700x400")
        root.update()
        taxi.goal = (taxi.x+12000, taxi.y-11000)
        taxi.route = [(taxi.x, taxi.y), taxi.goal]
        chart.draw(taxi)
        left, top, right, bottom = c.bbox("taxi-goal")
        assert left >= 0 and top >= 0 and right <= c.winfo_width() and bottom <= c.winfo_height()
        taxi.route = [(taxi.x, taxi.y)]
        chart.draw(taxi)
        assert not c.find_withtag("taxi-goal")

        root.geometry("960x560")
        root.update()
        taxi.restart()
        chart.zoom_by(old_zoom/chart.zoom)
        chart.draw(taxi)
        static = c.find_withtag("taxi-world")
        start = time.perf_counter()
        frames = 100
        for _ in range(frames):
            taxi.advance(1/60, True, False, False)
            chart.draw(taxi)
            root.update()
        elapsed = time.perf_counter()-start
        assert c.find_withtag("taxi-world") == static
        assert not errors, errors
        print(f"{layout.icao}: {len(layout.edges)} edges, {elapsed*1000/frames:.1f} ms/frame including motion")
    finally:
        root.destroy()


if __name__ == "__main__":
    check()
