"""Offline desktop test for the default ground screen, using real Tk events."""

import tkinter as tk
from vectorbench.ui import Panel, Aircraft, Diagnostics


def check(dpi):
    root = tk.Tk()
    root.tk.call("tk", "scaling", dpi / 72)
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    p = Panel(root, Aircraft(), Diagnostics(), 0)
    g = p.ground
    g.map.tiles = lambda *args: False
    c = g.canvas

    def frame(count=1):
        for _ in range(count):
            root.update()
            g.previous -= .05
            p.tick()
            p.render()
            root.update()
            assert not errors, errors

    try:
        frame()
        assert g.active and not p.outer.winfo_ismapped()
        assert p.diagnostics.ground is g.taxi.aircraft
        assert c.winfo_width() > 600 and c.winfo_height() > 500
        assert len(c.find_all())>10
        assert g.airport.winfo_width() > 120
        print("Ground", dpi, "dpi", g.taxi.layout.icao, len(g.layouts), c.winfo_geometry())
        c.focus_force()
        frame()
        c.event_generate("<KeyPress-w>")
        frame(6)
        assert g.taxi.velocity > .5
        heading = g.taxi.heading
        c.event_generate("<KeyPress-Left>")
        frame(3)
        c.event_generate("<KeyRelease-Left>")
        assert (heading-g.taxi.heading)%360 < 40 and heading != g.taxi.heading
        c.event_generate("<KeyRelease-w>")
        frame(60)
        assert not g.taxi.velocity and not g.keys
        right = g.buttons["right"]
        heading = g.taxi.heading
        right.event_generate("<ButtonPress-1>")
        frame(3)
        right.event_generate("<ButtonRelease-1>")
        frame()
        assert not g.pressed and 0 < (g.taxi.heading-heading)%360 < 40
        g.free.invoke()
        frame()
        assert g.challenge and len(g.taxi.route)>1
        g.free.invoke()
        frame()
        assert not g.challenge
        g.airport.focus_set()
        frame()
        g.airport.delete(0, "end")
        code = "NZKT" if "NZKT" in g.layouts else g.taxi.layout.icao
        g.airport.insert(0, code.lower())
        g.airport.event_generate("<Return>")
        frame()
        assert g.taxi.layout.icao == code and p.diagnostics.ground is g.taxi.aircraft
        c.event_generate("<KeyPress-Up>")
        frame(3)
        g.airport.focus_set()
        frame()
        assert not g.keys
        frame(60)
        assert not g.taxi.velocity
        assert g.active and g.taxi.layout.icao == code
        print("PASS keyboard, button steering, focus, free taxi, ICAO selection, airport search")
    finally:
        p.close()
        root.destroy()


if __name__ == "__main__":
    for scale in (96, 120):
        check(scale)
