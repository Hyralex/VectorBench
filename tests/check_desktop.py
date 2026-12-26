"""Offline Tk integration check. Uses a fake wall clock and no map network."""

import tkinter as tk
from dataclasses import replace

from vectorbench.aircraft import Aircraft
from vectorbench.exercises import FINAL, TAXI, GO_AROUND
from vectorbench.server import Diagnostics
from vectorbench.ui import Panel


def check(dpi):
    root = tk.Tk()
    root.tk.call("tk", "scaling", dpi / 72)
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)
    panel = Panel(root, Aircraft(), Diagnostics(), 0)
    panel.map.online = False
    panel.show_flight()
    now = 0.
    panel.motion.clock = lambda: now
    panel.motion.previous = 0
    panel.show_airport()
    window = panel.airport_window

    def draw(seconds=0):
        nonlocal now
        now += seconds
        panel.tick()
        root.update()
        panel.render()
        root.update()
        assert not errors, errors

    try:
        draw()
        print("DPI", dpi, "main", root.winfo_geometry(), "airport", window.window.winfo_geometry())
        assert root.winfo_height() <= 760
        for exercise in (TAXI, FINAL, GO_AROUND):
            window.choice.set(exercise.name)
            window.load()
            draw()
            assert window.canvas.find_withtag("live")
            window.run_button.invoke()
            draw(10)
            assert not panel.switches["parking_brake"].get()
            if exercise is TAXI:
                window.stop.invoke()
                draw(20)
                assert panel.exercise.elapsed == 10 and panel.aircraft.parking_brake
                window.resume.invoke()
                draw()
            window.close()
            panel.show_airport()
            window = panel.airport_window
            draw()
            assert window.choice.get() == exercise.name
            draw(exercise.waypoints[-1].seconds)
            assert panel.exercise.complete
            assert panel.run_button.cget("text") == window.run_button.cget("text") == "Replay"
            panel.run_button.invoke()
            draw()
            assert panel.exercise.running and panel.exercise.elapsed == 0
        draw(120)
        window.go.invoke()
        draw()
        assert panel.guidance and panel.motion.running
        draw(10)
        assert panel.aircraft.climb_rate == 1200
        panel.toggle()
        held = replace(panel.aircraft)
        draw(60)
        assert panel.aircraft == held
        panel.place(-37, 175)
        assert panel.guidance
        panel.preset.set("Cruise")
        panel.load_preset()
        draw()
        panel.tabs.select(panel.deck)
        draw()
        panel.deck.guide.invoke()
        draw()
        panel.fly_heading(48, -122)
        panel.select("speed", 130)
        panel.select("altitude", 5500)
        panel.select("climb_rate", 800)
        panel.toggle()
        draw(5)
        panel.aircraft.com1 = 122.5
        panel.aircraft.xpdr_ident = True
        panel.aircraft.tx_radio = 2
        panel.show_history()
        draw(5)
        assert panel.entries["com1"].get() == "122.5"
        assert "COM2 121.500  TX" in panel.radio_status.cget("text") and "IDENT" in panel.radio_status.cget("text")
        assert abs(panel.aircraft.speed - 130) < .01
        draw(150)
        assert panel.aircraft.altitude == 5500
        panel.show_airport()
        window = panel.airport_window
        for icao in ("NZHN", "NZCH", "KPAE"):
            window.airport.set(icao)
            window.change_pack(None)
            draw()
            assert panel.pack.icao == icao and not panel.guidance
            window.load()
            panel.toggle()
            draw(70)
            window.lineup.invoke()
            draw(30)
            assert panel.aircraft.values()["ON ANY RUNWAY"]
            window.exit.invoke()
            draw(60)
            assert not panel.aircraft.values()["ON ANY RUNWAY"]
        print("PASS desktop", dpi)
    finally:
        panel.close()
        root.destroy()


if __name__ == "__main__":
    for resolution in (96, 120):
        check(resolution)
