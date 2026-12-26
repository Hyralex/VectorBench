"""Single map and control panel for taxi, takeoff and guided flight."""

import math
import json
import sys
import os
import ctypes
from ctypes import wintypes
from dataclasses import replace
from bisect import bisect_left, bisect_right
import time
import tkinter as tk
from tkinter import ttk, messagebox
from concurrent.futures import ThreadPoolExecutor

from .taxidata import _fallback
from .openairports import AirportDB
from .mapview import MovingMap, pixels, coordinates
from .unified import UnifiedFlight, ROTATION_SPEED
from .guidance import heading_error
from .deck import Deck
from .profile import AltitudeProfile
from .navcontrols import NavControls
from .positions import PositionControls
from .routeview import RouteView

KEYS = {"a":"left","left":"left","w":"forward","up":"forward","d":"right","right":"right"}
WINDOWS_KEYS = {0x41:"left",0x25:"left",0x57:"forward",0x26:"forward",0x44:"right",0x27:"right"}

if sys.platform=="win32":
    _user32=ctypes.WinDLL("user32")
    _user32.GetForegroundWindow.restype=wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes=(wintypes.HWND,ctypes.POINTER(wintypes.DWORD))
    _user32.GetAsyncKeyState.argtypes=(ctypes.c_int,)
    _user32.GetAsyncKeyState.restype=ctypes.c_short
else:
    _user32=None


def foreground_keys():
    """Read held steering keys only while VectorBench owns the foreground window."""
    if _user32 is None:
        return set()
    window=_user32.GetForegroundWindow()
    pid=wintypes.DWORD()
    if not window or not _user32.GetWindowThreadProcessId(window,ctypes.byref(pid)) or pid.value!=os.getpid():
        return set()
    return {action for key,action in WINDOWS_KEYS.items() if _user32.GetAsyncKeyState(key)&0x8000}


class GroundView(ttk.Frame):
    def __init__(self, root, diagnostics, flight=None, layouts=None):
        super().__init__(root)
        self.diagnostics = diagnostics
        self.database = AirportDB() if layouts is None else None
        self.layouts = self.database.cached() if self.database else layouts
        if not self.layouts:
            self.layouts = {"KPAE":_fallback()}
        self.diagnostics.airport_layouts = self.layouts
        self.names = {code:f"{code}   {layout.name}" for code,layout in self.layouts.items()}
        if self.database:
            self.names.update({code:f"{code}   {row[0]}" for code,row in self.database.airports.items()})
        self.airport_positions = sorted((row[1],code,row[2],row[5]) for code,row in self.database.airports.items()) if self.database else []
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.pending = None
        self.settings_path = self.database.cache.parent / "flight-settings.json" if self.database else None
        self.saved_limits = None
        if self.settings_path:
            try:
                self.saved_limits = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except (OSError,ValueError):
                pass
        self.keys = set()
        self.pressed = None
        self.active = False
        self.text_input = False
        self.clock=time.monotonic
        self.previous = self.clock()
        self.real_climb_rate=0.
        self.real_turn_rate=0.
        self.held = False
        self.sim_rate = 1.
        self.display_mode = None
        self.last_profile_render = 0.
        self.destination = None
        self.updating = False
        header = ttk.Frame(self,padding=(14,8))
        header.pack(fill="x")
        self.mode = ttk.Label(header,foreground="#70eed1",font=("Segoe UI",15,"bold"),width=9)
        self.mode.pack(side="left")
        self.airport = ttk.Combobox(header,width=24,values=list(self.names.values())[:300])
        self.airport.pack(side="left",padx=5)
        self.airport.bind("<<ComboboxSelected>>",self.choose)
        self.airport.bind("<Return>",self.choose)
        self.airport.bind("<KeyRelease>",self.search)
        self.airport.bind("<FocusIn>",self.focus_search)
        self.airport.bind("<FocusOut>",lambda e:self.end_text_input())
        ttk.Button(header,text="Restart",command=self.restart).pack(side="left",padx=4)
        ttk.Button(header,text="Follow",command=self.follow).pack(side="left")
        self.hold = ttk.Button(header,text="Hold",command=self.toggle_hold)
        self.hold.pack(side="left",padx=3)
        ttk.Label(header,text="Sim").pack(side="left",padx=(6,0))
        self.rate_value=tk.StringVar(value="1×")
        self.rate_selector=ttk.Combobox(header,textvariable=self.rate_value,width=4,state="readonly",
                                         values=("0.5×","1×","2×","4×","8×"))
        self.rate_selector.pack(side="left",padx=(3,0))
        self.rate_selector.bind("<<ComboboxSelected>>",self.change_rate)
        self.radio = ttk.Combobox(header,state="readonly",width=18)
        self.radio.pack(side="right",padx=5)
        self.radio.bind("<<ComboboxSelected>>",self.tune)

        self.bottom = ttk.Frame(self,padding=(12,5))
        self.bottom.pack(side="bottom",fill="x")
        self.connection = ttk.Label(self.bottom,foreground="#afc7d3",justify="left")
        self.connection.pack(side="left")
        self.info = ttk.Label(self.bottom,font=("Consolas",11,"bold"))
        self.info.pack(side="left",padx=12)
        self.help = ttk.Label(self.bottom,foreground="#afc7d3",justify="right")
        self.help.pack(side="right")
        body = ttk.Frame(self)
        body.pack(fill="both",expand=True)
        right = ttk.Frame(body,padding=(5,0,8,0),width=410)
        right.pack(side="right",fill="y")
        right.pack_propagate(False)
        self.tabs = ttk.Notebook(right,width=397)
        self.tabs.pack(fill="both",expand=True)
        instruments = ttk.Frame(self.tabs)
        self.tabs.add(instruments,text="Flight")
        self.deck = Deck(instruments,self)
        self.deck.pack(fill="both",expand=True)
        config=ttk.Frame(instruments,padding=(3,3))
        config.pack(side="bottom",fill="x")
        self.config_buttons={}
        for column,name in enumerate(("gear_down","engine_running","parking_brake")):
            button=ttk.Button(config,width=0,command=lambda key=name:self.toggle_configuration(key))
            config.columnconfigure(column,weight=1,uniform="aircraft_controls")
            button.grid(row=0,column=column,sticky="ew",padx=2)
            self.config_buttons[name]=button
        self.controls = ttk.Frame(instruments,padding=(3,8))
        self.controls.pack(side="bottom",fill="x")
        self.buttons = {}
        for key,label in (("left","← Left"),("forward","↑ Forward"),("right","Right →")):
            button = ttk.Button(self.controls,text=label,width=8,takefocus=False)
            button.pack(side="left",padx=3,ipady=8,expand=True)
            button.bind("<ButtonPress-1>",lambda e,k=key:self.press(k))
            button.bind("<ButtonRelease-1>",self.release)
            self.buttons[key] = button
        self.setup = ttk.Frame(self.tabs,padding=8)
        self.tabs.add(self.setup,text="Setup")
        self.setup.columnconfigure(1,weight=1)
        self.entries = {}
        self.fields = (
            ("latitude","Latitude (°)",float),("longitude","Longitude (°)",float),
            ("altitude","Altitude MSL (ft)",float),("field_elevation","Field elevation (ft)",float),
            ("heading","True heading (°)",float),("speed","Groundspeed (kt)",float),
            ("climb_rate","Vertical speed (ft/min)",float),("callsign","Callsign",str),
            ("com1","COM1 (MHz)",float),("com2","COM2 (MHz)",float),
            ("squawk","Squawk",str),("flaps","Flaps (0–3)",int),
            ("max_bank","Max bank (°)",float),("max_speed","Max speed (kt)",float),
            ("speed_rate","Flight speed rate (kt/s)",float),("takeoff_rate","Takeoff rate (kt/s)",float))
        self.limit_names={"max_bank","max_speed","speed_rate","takeoff_rate"}
        for row,(name,label,_) in enumerate(self.fields):
            ttk.Label(self.setup,text=label).grid(row=row,column=0,sticky="w",pady=0)
            entry=ttk.Entry(self.setup,width=13,style="Setup.TEntry")
            entry.grid(row=row,column=1,sticky="ew",padx=(6,0),pady=0)
            entry.bind("<FocusIn>",lambda e:self.begin_text_input())
            entry.bind("<FocusOut>",lambda e:self.end_text_input())
            self.entries[name]=entry
        buttons=ttk.Frame(self.setup)
        buttons.grid(row=len(self.fields),columnspan=2,sticky="ew",pady=5)
        ttk.Button(buttons,text="Apply",command=self.apply_setup,style="Accent.TButton").pack(side="left",expand=True,fill="x")
        ttk.Button(buttons,text="Read live",command=self.read_setup).pack(side="left",padx=5)
        ttk.Label(self.setup,text="Hold before editing position or motion.",foreground="#a9c5d4").grid(row=len(self.fields)+1,columnspan=2,sticky="w")
        self.baseline={}
        self.tabs.bind("<<NotebookTabChanged>>",self.tab_changed)
        left = ttk.Frame(body)
        left.pack(side="left",fill="both",expand=True)
        self.profile = AltitudeProfile(left,self)
        self.profile.pack(side="bottom",fill="x")
        self.canvas = tk.Canvas(left,bg="#152a38",highlightthickness=0,takefocus=True)
        self.canvas.pack(fill="both",expand=True)
        self.map = MovingMap(self.canvas,self.pick_world)
        self.map.online = True
        self.map.zoom = 18
        self.map.move.configure(text="Select airport / place aircraft")
        self.canvas.bind("<Double-Button-1>",self.select_location)
        self.canvas.bind("<Button-1>",lambda e:self.canvas.focus_set(),add="+")
        self.canvas.bind("<KeyPress>",self.key)
        self.canvas.bind("<KeyRelease>",self.key)
        root.bind("<KeyPress>",self.key,add="+")
        root.bind("<KeyRelease>",self.key,add="+")
        root.bind("<FocusOut>",self.lost_focus,add="+")
        root.bind("<Map>",self.mapped,add="+")
        self.load("NZAA" if "NZAA" in self.layouts else next(iter(self.layouts)))
        self.route = RouteView(self.tabs, self)
        self.tabs.insert(1, self.route, text="Flight plan")
        self.navcontrols = NavControls(instruments, self)
        self.positions = PositionControls(self.setup, self)
        self.positions.grid(row=len(self.fields)+2, columnspan=2, sticky="ew", pady=4)

    def replace_plan(self, plan):
        nav = self.model.nav
        if nav.index is not None:
            self.tick()
            confirmed = messagebox.askyesno("Replace flight plan",
                "Disconnect route tracking and replace the flight plan?", parent=self)
            self.previous = self.clock()
            if not confirmed:
                return False
            nav.disconnect()
        return True

    unified_controls = True
    exercise = None

    @property
    def aircraft(self):
        return self.model.aircraft

    @property
    def control_mode(self):
        return self.model.mode

    @property
    def guidance(self):
        if self.model.mode=="Runway":
            return self.model
        return self.model.guidance

    def select(self,name,value):
        self.tick()
        self.model.select("target_altitude" if name=="altitude" else name,value)

    def direct(self):
        pass

    def engage(self):
        pass

    def mapped(self,event):
        if event.widget is self.winfo_toplevel() and self.active:
            self.after_idle(self.canvas.focus_force)

    @property
    def taxi(self):
        return self.model.taxi

    def activate(self):
        self.active = True
        self.diagnostics.ground = self.model.aircraft
        self.previous = self.clock()
        self.pack(fill="both",expand=True)
        self.after_idle(self.canvas.focus_force)

    def deactivate(self):
        self.stop()
        self.active = False
        self.diagnostics.ground = None
        self.pack_forget()

    def change_rate(self,event=None):
        self.tick()
        self.sim_rate=float(self.rate_value.get().rstrip("×"))
        self.diagnostics.simulation_rate=self.sim_rate
        self.canvas.focus_set()

    def toggle_configuration(self,name):
        try:
            self.tick()
            self.model.set_configuration(name,not getattr(self.aircraft,name))
            self.refresh_configuration()
            self.canvas.focus_set()
        except ValueError as error:
            messagebox.showinfo("Aircraft control",str(error),parent=self)

    def refresh_configuration(self):
        a=self.aircraft
        states={"gear_down":("Gear\nDOWN" if a.gear_down else "Gear\nUP",a.gear_down),
                "engine_running":("Engine\nON" if a.engine_running else "Engine\nOFF",a.engine_running),
                "parking_brake":("Park brake\nON" if a.parking_brake else "Park brake\nOFF",a.parking_brake)}
        for name,(label,active) in states.items():
            button=self.config_buttons[name]
            button.configure(text=label,style="Accent.TButton" if active else "TButton")
            button.state(["disabled"] if name=="engine_running" and self.model.mode=="Flight" and a.engine_running else ["!disabled"])

    def toggle_hold(self):
        self.tick()
        self.held = not self.held
        if self.held:
            self.model.history.record(self.aircraft)
        self.hold.configure(text="Resume" if self.held else "Hold")
        self.stop()

    def follow(self):
        self.map.follow()
        self.canvas.focus_set()

    def begin_text_input(self):
        self.text_input=True
        self.stop()

    def end_text_input(self):
        self.text_input=False

    def focus_search(self,event):
        self.begin_text_input()
        self.airport.selection_range(0,"end")

    def search(self,event):
        if event.keysym not in ("Return","Escape","Up","Down"):
            term = self.airport.get().strip().lower()
            self.airport.configure(values=[v for v in self.names.values() if term in v.lower()][:300])

    def choose(self,event=None):
        term = self.airport.get().strip().lower()
        code = next((k for k,v in self.names.items() if k.lower()==term or v.lower()==term),None)
        code = code or next((k for k,v in self.names.items() if term and term in v.lower()),None)
        if code:
            self.select_airport(code)

    def select_location(self,event):
        if self.map.view:
            x,y,size = self.map.view
            self.pick_world(*coordinates(x+event.x,y+event.y,size))

    def pick_world(self,lat,lon):
        t = self.taxi
        if self.model.mode != "Flight":
            x,y = t.layout.xy(lat,lon)
            gap,_,_ = t.nearest((x,y))
            if gap < 30 and self.map.zoom >= 15:
                self.model.reposition(x,y,30)
                self.display_mode = None
                self.follow()
                return
        if self.database and self.database.airports:
            self.select_airport(self.database.nearest(lat,lon))

    def select_airport(self,code):
        if self.model.nav.approach and code != self.model.nav.approach.layout.icao:
            self.deck.error = "Disconnect APP before changing the destination."
            self.airport.set(self.names[self.model.nav.approach.layout.icao])
            return
        if code in self.layouts:
            if self.model.mode == "Flight":
                self.destination = self.layouts[code]
                self.airport.set(self.names[code])
                self.map.center = (self.destination.lat,self.destination.lon)
                self.map.zoom = 15
            else:
                self.load(code)
        elif self.database and self.pending is None:
            self.stop()
            self.airport.set(f"Downloading {code}…")
            self.pending = (code,self.worker.submit(self.database.download,code))

    def load(self,code):
        limits = self.model.limits() if hasattr(self,"model") else self.saved_limits
        try:
            model = UnifiedFlight(self.layouts[code],limits)
        except (TypeError,ValueError):
            model = UnifiedFlight(self.layouts[code])
        self.install_model(model)

    def install_model(self, model, held=False):
        self.stop()
        history = self.model.history if hasattr(self, "model") else None
        self.model = model
        code = self.taxi.layout.icao
        if history is not None:
            self.model.history = history
            history.relocate(self.aircraft)
        self.map.history = self.model.history
        self.destination = None
        self.display_mode = None
        if self.active:
            self.diagnostics.ground = self.model.aircraft
        self.airport.set(self.names[code])
        self.channels = {f"{name}  {freq:.3f}":freq for _,freq,name in self.taxi.layout.frequencies}
        self.radio.configure(values=list(self.channels))
        self.map.zoom = 12 if model.mode == "Flight" else 18
        self.held = held
        self.previous = self.clock()
        self.real_climb_rate=self.real_turn_rate=0.
        self.hold.configure(text="Resume" if held else "Hold")
        if held:
            self.profile.fit()
        self.follow()
        self.read_setup()

    def tune(self,event=None):
        if self.radio.get() in self.channels:
            self.model.aircraft.com1 = self.channels[self.radio.get()]
        self.canvas.focus_set()

    def restart(self):
        self.stop()
        self.destination = None
        self.airport.set(self.names[self.taxi.layout.icao])
        self.map.clear_ruler()
        self.model.restart()
        self.previous=self.clock()
        self.real_climb_rate=self.real_turn_rate=0.
        self.display_mode = None
        self.profile.fit()
        self.map.zoom = 18
        self.follow()

    def clear_trail(self):
        self.tick()
        confirmed = messagebox.askyesno("Clear flight history", "Clear the map trail and altitude history?", parent=self)
        self.previous = self.clock()
        if confirmed:
            self.model.history.reset(self.aircraft)
            self.map._trail_cache = None
            self.profile.fit()
            self.canvas.focus_set()

    def stop(self,event=None):
        self.keys.clear()
        if self.pressed and self.buttons[self.pressed].grab_current()==self.buttons[self.pressed]:
            self.buttons[self.pressed].grab_release()
        self.pressed = None

    def lost_focus(self,event):
        self.after_idle(self.check_focus)

    def check_focus(self):
        focus = str(self.tk.call("focus"))
        if not focus:
            self.stop()

    def key(self,event):
        name = event.keysym.lower()
        if name not in KEYS:
            return
        if event.type == tk.EventType.KeyRelease:
            self.keys.discard(name)
            return "break" if self.active and self.model.mode=="Ground" else None
        if not self.active or self.model.mode!="Ground" or self.tabs.index("current") != 0:
            return
        if isinstance(event.widget,(ttk.Entry,ttk.Combobox,tk.Entry)) or event.state & 12:
            return
        self.keys.add(name)
        return "break"

    def press(self,key):
        self.canvas.focus_set()
        self.pressed = key
        self.buttons[key].grab_set()
        return "break"

    def release(self,event):
        self.pressed = None
        if event.widget.grab_current() == event.widget:
            event.widget.grab_release()
        return "break"

    def brake_or_level(self):
        self.tick()
        self.model.select("climb_rate",0)
        if self.model.mode=="Runway":
            self.model.select("speed",0)

    def tab_changed(self,event):
        self.stop()
        if self.tabs.select()==str(self.setup):
            self.refresh_setup()
        elif hasattr(self, "route") and self.tabs.select() == str(self.route):
            self.route.user.focus_set()
        elif hasattr(self,"model"):
            self.canvas.focus_set()

    def read_setup(self):
        self.baseline={}
        self.switch_baseline={}
        self.refresh_setup(force=True)

    def refresh_setup(self,force=False):
        if not hasattr(self,"model"):
            return
        focus = str(self.tk.call("focus"))
        for name,_,converter in self.fields:
            entry=self.entries[name]
            if not force and (focus==str(entry) or entry.get()!=self.baseline.get(name)):
                continue
            value=getattr(self.model if name in self.limit_names else self.aircraft,name)
            text=f"{value:.6f}".rstrip("0").rstrip(".") if converter is float else str(value)
            if entry.get()!=text:
                entry.delete(0,"end")
                entry.insert(0,text)
            self.baseline[name]=text

    def apply_setup(self):
        try:
            changes={name:converter(self.entries[name].get()) for name,_,converter in self.fields
                     if self.entries[name].get()!=self.baseline[name]}
            limits=self.model.limits()
            limit_changes={name:changes.pop(name) for name in self.limit_names if name in changes}
            limits.update(limit_changes)
            motion={"latitude","longitude","altitude","field_elevation","heading","speed","climb_rate"}
            if motion & changes.keys() and not self.held:
                raise ValueError("Hold the simulation before editing position or motion.")
            candidate=replace(self.aircraft,**changes)
            candidate.validate()
            if candidate.altitude>candidate.field_elevation and not candidate.engine_running:
                raise ValueError("Engine must be running for guided flight.")
            if motion & changes.keys() and candidate.altitude>candidate.field_elevation:
                from .guidance import Guidance
                guidance=Guidance(candidate,max_bank=limits["max_bank"],max_speed=limits["max_speed"],speed_rate=limits["speed_rate"])
            else:
                guidance=None
            if limit_changes:
                self.model.configure_limits(**limits)
            if motion & changes.keys():
                self.model.nav.disconnect()
            self.aircraft.apply(candidate)
            if motion & changes.keys():
                self.model.guidance=guidance
                if guidance:
                    guidance.aircraft=self.aircraft
                    self.model.heading=guidance.heading
                    self.model.speed=guidance.speed
                    self.model.climb_rate=guidance.climb_rate
                    self.model.target_altitude=guidance.altitude
                else:
                    self.model.mode="Ground"
                self.model.sync_taxi()
                self.model.update_mode()
                self.display_mode=None
                if {"latitude","longitude","altitude"} & changes.keys():
                    self.model.history.relocate(self.aircraft)
                self.follow()
            if limit_changes and self.settings_path:
                try:
                    temp=self.settings_path.with_suffix(".tmp")
                    temp.write_text(json.dumps(self.model.limits(),indent=2),encoding="utf-8")
                    temp.replace(self.settings_path)
                except OSError:
                    self.model.notice="Flight limits applied for this session."
            self.read_setup()
        except ValueError as error:
            messagebox.showerror("Aircraft setup",str(error),parent=self)

    def tick(self):
        now = self.clock()
        dt,self.previous = max(0.,now-self.previous),now
        active = {KEYS[k] for k in self.keys}
        if self.active and self.model.mode=="Ground" and not self.text_input and self.tabs.index("current") == 0:
            active.update(foreground_keys())
        if self.pressed:
            active.add(self.pressed)
        for key,button in self.buttons.items():
            button.state(["pressed" if key in active else "!pressed"])
        if (not self.pending or self.model.mode=="Flight") and not self.held:
            old_altitude,old_heading=self.aircraft.altitude,self.aircraft.heading
            self.model.advance(dt*self.sim_rate,"forward" in active,"left" in active,"right" in active)
            if dt>1e-6:
                self.real_climb_rate=(self.aircraft.altitude-old_altitude)*60/dt
                self.real_turn_rate=heading_error(self.aircraft.heading,old_heading)/dt
            if self.destination and self.model.mode=="Flight":
                a = self.model.aircraft
                x,y = self.destination.xy(a.latitude,a.longitude)
                if self.taxi.layout is not self.destination and math.hypot(x,y)<5000 and a.altitude>self.destination.elevation:
                    self.model.arrive_at(self.destination)
        else:
            self.real_climb_rate=self.real_turn_rate=0.
        if self.destination is self.taxi.layout:
            self.destination = None
            self.channels = {f"{name}  {freq:.3f}":freq for _,freq,name in self.taxi.layout.frequencies}
            self.radio.configure(values=list(self.channels))

    def overlay(self,project,size):
        c = self.canvas
        w,h = c.winfo_width(),c.winfo_height()
        zoom = self.map.zoom
        # Geographic airport overlays share the same Web Mercator projection as the basemap.
        if zoom>=13:
            for layout in self.layouts.values():
                center = project(layout.lat,layout.lon)
                scale = size/(40075016.7*max(.05,math.cos(math.radians(layout.lat))))
                margin = 6500*scale + 50
                if not (-margin<center[0]<w+margin and -margin<center[1]<h+margin):
                    continue
                def point(p):
                    return project(*layout.coordinates(*p))
                def line(a,b,color,width):
                    x,y=point(a);u,v=point(b)
                    if max(x,u)<-40 or min(x,u)>w+40 or max(y,v)<-40 or min(y,v)>h+40:
                        return
                    c.create_line(x,y,u,v,fill=color,width=max(1,width),capstyle="round")
                for a,b,width,parking,name in layout.edges:
                    line(a,b,"#495868",width*scale)
                for a,b,width,p,s in layout.runways:
                    line(a,b,"#182431",width*scale)
                    line(a,b,"#e1ebee",1)
                    if zoom>=15:
                        for q,label in ((a,p),(b,s)):
                            c.create_text(*point(q),text=label,fill="white",font=("Segoe UI",10,"bold"))
                for a,b,width,parking,name in layout.edges:
                    line(a,b,"#e6c36c" if not parking else "#bca264",1.4)
                if zoom>=17:
                    labels=[]
                    for a,b,width,parking,name in layout.edges:
                        if name and not parking:
                            q=point(((a[0]+b[0])/2,(a[1]+b[1])/2))
                            if 0<q[0]<w and 0<q[1]<h and all(math.dist(q,z)>80 for z in labels):
                                labels.append(q)
                                c.create_text(*q,text=name,fill="#ffdc72",font=("Segoe UI",9,"bold"))
                    for x,y,name in layout.stands:
                        q=point((x,y))
                        if 0<q[0]<w and 0<q[1]<h:
                            c.create_text(*q,text=name,fill="#e0edf6",font=("Segoe UI",8))
                    for q in layout.stops:
                        x,y=point(q)
                        c.create_line(x-5,y,x+5,y,fill="#ff8979",width=3)
        if self.database:
            count=0
            left,top,size = self.map.view
            north = coordinates(left,top,size)[0]
            south = coordinates(left,top+h,size)[0]
            first = bisect_left(self.airport_positions,(south,))
            last = bisect_right(self.airport_positions,(north,"\uffff"))
            for lat,code,lon,kind in self.airport_positions[first:last]:
                if zoom<7 and kind!="large_airport" or zoom<10 and kind=="small_airport":
                    continue
                x,y=project(lat,lon)
                if 0<x<w and 25<y<h-25:
                    if code==self.taxi.layout.icao and zoom>=15:
                        continue
                    color="#70eed1" if code in self.layouts else "#f8d477"
                    c.create_oval(x-3,y-3,x+3,y+3,fill=color,outline="")
                    c.create_text(x+6,y,text=code,anchor="w",fill=color)
                    count+=1
                    if count>=250:
                        break

        self.route.draw(project, size)
        approach = self.model.nav.approach
        if approach:
            marks = []
            for miles in (0, 3, 5, 10, 15):
                lat, lon, _ = approach.position(miles)
                px, py = project(lat, lon)
                marks.append((px, py))
                if miles and zoom >= 10:
                    c.create_oval(px-3, py-3, px+3, py+3, fill="white", outline="#142738")
                    c.create_text(px+6, py, anchor="w", text=f"{miles} NM", fill="white")
            c.create_line(*marks, fill="#64ffc4", width=2, dash=(6, 4))

    def render(self):
        self.route.poll()
        if self.pending and self.pending[1].done():
            code,future=self.pending
            self.pending=None
            try:
                self.layouts[code]=future.result()
                self.select_airport(code)
            except Exception as error:
                self.airport.set(self.names[self.taxi.layout.icao])
                messagebox.showerror("Airport download",str(error),parent=self)
        m=self.model
        a=m.aircraft
        if self.display_mode!=m.mode:
            previous=self.display_mode
            self.display_mode=m.mode
            self.keys.clear()
            self.pressed=None
            self.controls.pack_forget()
            self.navcontrols.pack_forget()
            if m.mode == "Flight":
                self.navcontrols.pack(side="bottom", fill="x")
            if m.mode=="Ground":
                self.controls.pack(side="bottom",fill="x")
            if m.mode=="Flight" and previous=="Runway" and self.map.center is None:
                self.map.zoom=14
            self.canvas.focus_set()
        self.map.draw(a,self.guidance,overlay=self.overlay)
        now = self.clock()
        if now - self.last_profile_render >= .5:
            self.profile.render()
            self.last_profile_render = now
        self.deck.render()
        if m.mode == "Flight":
            self.navcontrols.render()
        self.refresh_configuration()
        if self.tabs.select()==str(self.setup):
            self.refresh_setup()
        self.mode.configure(text=m.mode.upper())
        self.info.configure(text=f"{a.heading:03.0f}° · {a.speed:.0f} kt · {a.altitude:.0f} ft")
        channel=next((name for name,freq in self.channels.items() if abs(freq-a.com1)<.0001),f"COM1 {a.com1:.3f}")
        if self.radio.get()!=channel:
            self.radio.set(channel)
        hint = {"Ground":"W A D / arrows · release to brake",
                "Runway":"Select speed and positive VS to lift off at 110 kt",
                "Flight":f"Real-time VS {self.real_climb_rate:+.0f} ft/min · Turn {self.real_turn_rate:+.1f}°/s"}[m.mode]
        if self.held:
            hint="Held · Resume to continue"
        elif m.nav.status.startswith("Go-around"):
            hint=m.nav.status
        elif m.mode == "Runway" and m.speed == 0 and a.speed > 0:
            hint = "Braking · Runway rollout"
        elif self.pending:
            hint=f"Downloading {self.pending[0]}…"
        self.help.configure(text=hint)
        client=next(iter(self.diagnostics.clients.values()),"No client connected")
        self.connection.configure(text=f"{client[:23]}\nXPDR {a.squawk} · © OpenStreetMap")
