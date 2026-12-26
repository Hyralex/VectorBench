"""Exercise the actual desktop rate selector with an injected monotonic clock."""
import tkinter as tk
from vectorbench.ui import Panel,Aircraft,Diagnostics
from vectorbench.guidance import heading_error

root=tk.Tk()
panel=Panel(root,Aircraft(),Diagnostics(),0)
view=panel.ground
view.map.tiles=lambda *args:False
root.update()
clock=0.
view.clock=lambda:clock
view.previous=clock
try:
    for rate in (.5,1,2,4,8):
        aircraft=view.aircraft
        aircraft.altitude=4000
        aircraft.speed=130
        aircraft.heading=90
        aircraft.climb_rate=1200
        aircraft.parking_brake=False
        model=view.model
        model.mode="Flight"
        model.guidance=model.new_guidance(aircraft)
        model.guidance.bank=25
        model.select("heading",270)
        model.select("climb_rate",1200)
        view.rate_value.set(f"{rate:g}×")
        view.rate_selector.event_generate("<<ComboboxSelected>>")
        root.update()
        assert view.sim_rate==rate and panel.diagnostics.simulation_rate==rate
        altitude,heading=aircraft.altitude,aircraft.heading
        # Slow GUI frames must count fully toward elapsed simulation time.
        for _ in range(4):
            clock+=.5
            view.tick()
        climb=aircraft.altitude-altitude
        turn=heading_error(aircraft.heading,heading)
        assert abs(climb-40*rate)<.1,(rate,climb)
        assert abs(turn-6*rate)<.1,(rate,turn)
        assert abs(view.real_climb_rate-1200*rate)<.1
        assert abs(view.real_turn_rate-3*rate)<.1
        assert aircraft.climb_rate==1200
        print(f"{rate:g}x: +{climb:.1f} ft, +{turn:.1f} deg in 2 real seconds")
        view.toggle_hold()
        held=aircraft.altitude,aircraft.heading
        clock+=5
        view.tick()
        assert held==(aircraft.altitude,aircraft.heading)
        assert view.real_climb_rate==view.real_turn_rate==0
        view.toggle_hold()
        clock+=.5
        view.tick()
        assert abs(aircraft.altitude-held[0]-10*rate)<.1
finally:
    panel.close()
    root.destroy()
