"""Exercise the default desktop map and automatic control changes without network."""
import tkinter as tk
from types import SimpleNamespace
from vectorbench.flightplan import FlightPlan, Fix
from vectorbench.navigation import runways
from vectorbench.ui import Panel, Aircraft, Diagnostics
from vectorbench.taxi import bearing

for dpi in (96,120):
    root=tk.Tk()
    root.tk.call("tk","scaling",dpi/72)
    panel=Panel(root,Aircraft(),Diagnostics(),0)
    view=panel.ground
    view.map.tiles=lambda *args:False
    root.update()
    view.render()
    root.update()
    model=view.model
    aircraft=model.aircraft
    canvas=view.canvas
    assert view.controls.winfo_ismapped()
    assert view.deck.winfo_ismapped()
    assert all(b.winfo_ismapped() for b in view.config_buttons.values())
    view.config_buttons["engine_running"].invoke()
    assert not aircraft.engine_running
    view.config_buttons["engine_running"].invoke()
    assert aircraft.engine_running
    view.config_buttons["gear_down"].invoke()
    assert not aircraft.gear_down
    view.config_buttons["gear_down"].invoke()
    assert aircraft.gear_down
    view.config_buttons["parking_brake"].invoke()
    assert not aircraft.parking_brake
    view.config_buttons["parking_brake"].invoke()
    assert aircraft.parking_brake
    view.config_buttons["parking_brake"].invoke()
    assert not aircraft.parking_brake
    view.rate_value.set("4×")
    view.change_rate()
    assert view.sim_rate==4
    view.previous-=.05
    view.keys.add("w")
    view.tick()
    assert aircraft.speed>1
    view.keys.clear()
    view.rate_value.set("1×")
    view.change_rate()
    model.restart()
    root.update()
    assert str(root.tk.call("focus"))==str(canvas)
    canvas.event_generate("<KeyPress-Up>")
    root.update()
    assert "up" in view.keys
    for _ in range(15):
        view.previous-=.05
        view.tick()
    assert aircraft.speed>1
    canvas.event_generate("<KeyRelease-Up>")
    root.update()
    assert not view.keys
    heading = aircraft.heading
    canvas.event_generate("<KeyPress-Left>")
    for _ in range(6):
        view.previous-=.05
        view.tick()
    canvas.event_generate("<KeyRelease-Left>")
    assert aircraft.heading!=heading
    assert view.deck.controls["heading"].selected==aircraft.heading
    canvas.event_generate("<KeyPress-w>")
    root.update()
    assert "w" in view.keys
    canvas.event_generate("<KeyRelease-w>")
    root.update()
    assert not view.keys
    assert len(canvas.find_all())>10
    runway=aircraft.airport.runways[0]
    p,q=runway[:2]
    start=(p[0]*.9+q[0]*.1,p[1]*.9+q[1]*.1)
    model.reposition(*start,30)
    view.render()
    root.update()
    assert model.mode=="Runway" and view.deck.winfo_ismapped()
    assert not view.controls.winfo_ismapped()
    view.select("heading",bearing(p,q))
    view.deck.controls["speed"].command(140)
    view.deck.controls["climb_rate"].command(800)
    for _ in range(600):
        model.advance(.1)
        if model.mode=="Flight":break
    view.render()
    root.update()
    assert model.mode=="Flight"
    assert view.canvas is canvas
    assert view.deck.winfo_ismapped()
    assert view.deck.controls["speed"].selected==140
    panel_size=view.tabs.winfo_geometry()
    map_size=canvas.winfo_geometry()
    view.tabs.select(view.setup)
    root.update()
    assert view.tabs.winfo_geometry()==panel_size
    assert canvas.winfo_geometry()==map_size
    assert view.entries["max_bank"].winfo_ismapped()
    assert not any(b.winfo_ismapped() for b in view.config_buttons.values())
    assert view.entries["takeoff_rate"].winfo_y()+view.entries["takeoff_rate"].winfo_height() < view.setup.winfo_height()
    view.settings_path=None
    view.entries["max_bank"].delete(0,"end")
    view.entries["max_bank"].insert(0,"20")
    view.entries["max_speed"].delete(0,"end")
    view.entries["max_speed"].insert(0,"450")
    view.entries["speed_rate"].delete(0,"end")
    view.entries["speed_rate"].insert(0,"6")
    view.entries["com1"].delete(0,"end")
    view.entries["com1"].insert(0,"122.5")
    view.apply_setup()
    assert aircraft.com1==122.5
    assert model.max_bank==20 and model.max_speed==450 and model.speed_rate==6
    view.tabs.select(view.deck.master)
    root.update()
    view.render()
    assert view.deck.controls["speed"].bounds[1]==450
    assert panel.diagnostics.ground is aircraft
    assert aircraft.altitude>aircraft.field_elevation
    model.advance(20)
    view.render()
    profile=view.profile
    profile.render()
    assert profile.canvas.winfo_ismapped()
    assert canvas.find_withtag("flight-trail")
    assert profile.canvas.find_withtag("altitude-trail")
    assert profile.canvas.find_withtag("profile-marker")
    left,right,start,end=profile.bounds
    profile.hover(SimpleNamespace(x=(left+right)/2))
    assert view.map.inspected is profile.selected
    view.render()
    assert canvas.find_withtag("history-marker")
    profile.zoom(SimpleNamespace(x=(left+right)/2,delta=120))
    assert profile.bounds[3]-profile.bounds[2]<end-start
    profile.follow()
    assert profile.following and view.map.inspected is None
    profile.fit()
    assert profile.bounds[2]==0 and profile.bounds[3]==model.history.distance_nm
    assert "NM" in profile.readout.cget("text")
    height = canvas.winfo_height()
    profile.toggle()
    root.update()
    assert canvas.winfo_height() > height and not profile.canvas.winfo_ismapped()
    profile.toggle()
    root.update()
    view.route.set_plan(FlightPlan("ORIG", "DEST", (Fix("ORIG", -35, 179), Fix("DEST", -35, -179))))
    view.render()
    assert abs(view.map.center[1]) > 179 and canvas.find_withtag("route-leg")
    view.navcontrols.buttons["Direct"].invoke()
    assert model.nav.index == 1
    view.navcontrols.buttons["AP off"].invoke()
    assert not model.nav.active
    layout = view.taxi.layout
    runway = next(iter(runways(layout)))
    view.positions.place(layout, runway, 5)
    root.update()
    view.render()
    assert view.held and view.aircraft is panel.diagnostics.ground
    view.navcontrols.buttons["APP"].invoke()
    assert view.model.nav.approach.label == runway
    view.model.advance(20)
    view.render()
    profile.render()
    assert view.model.nav.loc and view.model.nav.gs
    view.toggle_hold()
    view.rate_value.set("8×")
    view.change_rate()
    view.previous -= 22
    view.tick()
    view.render()
    root.update()
    assert view.model.mode == "Runway" and view.aircraft.speed == 0
    assert not view.navcontrols.winfo_ismapped()
    view.restart()
    assert len(view.model.history.samples)==1 and profile.selected is None
    print("PASS",dpi,canvas.winfo_geometry(),model.mode,aircraft.speed,aircraft.altitude)
    panel.close()
    root.destroy()
