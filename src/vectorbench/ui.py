"""Desktop aircraft control panel."""

import asyncio
from .mapview import MovingMap
import time
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

from .aircraft import Aircraft, MotionClock
from .airport import coordinates, ELEVATION
from .airportview import AirportWindow
from .exercises import ExerciseClock
from .server import Diagnostics, start_server


FIELDS = (
    ("latitude", "Latitude (°)", float), ("longitude", "Longitude (°)", float),
    ("altitude", "Altitude MSL (ft)", float), ("field_elevation", "Field elevation (ft)", float),
    ("heading", "True heading (°)", float), ("speed", "Groundspeed (kt)", float),
    ("climb_rate", "Vertical speed (ft/min)", float), ("callsign", "Callsign", str),
    ("com1", "COM1 (MHz)", float), ("com2", "COM2 (MHz)", float),
    ("squawk", "Squawk", str), ("flaps", "Flaps (0–3)", int),
)


class Panel:
    def __init__(self, root: tk.Tk, aircraft: Aircraft, diagnostics: Diagnostics, port: int):
        self.root = root
        self.aircraft = aircraft
        self.diagnostics = diagnostics
        self.startup = replace(aircraft)
        self.initial = replace(aircraft)
        self.loaded_preset = "Initial"
        self.motion = MotionClock(aircraft)
        self.exercise = None
        self.airport_window = None
        self.radio_values = None
        self.closed = False
        root.title("VectorBench | Aircraft simulator")
        root.geometry("1120x760")
        root.minsize(930, 720)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background="#101d2a", foreground="#e1ebf2", font=("Segoe UI", 10))
        style.configure("TFrame", background="#101d2a")
        style.configure("TLabel", background="#101d2a")
        accent = "#5de5c5"
        style.configure("TButton", padding=(9,6), background="#263e54", foreground="white",
                        bordercolor="#415b71", lightcolor="#263e54", darkcolor="#263e54")
        style.map("TButton", background=[("pressed","#146574"), ("active","#365973")])
        style.configure("Accent.TButton", background=accent, foreground="#082c31",
                        bordercolor=accent, lightcolor=accent, darkcolor=accent, font=("Segoe UI",10,"bold"))
        style.map("Accent.TButton", background=[("pressed","#30b8a2"),("active","#97f7de")])
        for kind in ("TEntry", "TCombobox"):
            style.configure(kind, fieldbackground="#203549", foreground="white", insertcolor="white",
                            background="#29465c", arrowcolor="white", padding=4, bordercolor="#486477",
                            lightcolor="#203549", darkcolor="#203549", selectbackground="#146b88",
                            selectforeground="white")
            style.map(kind, fieldbackground=[("readonly","#203549"),("focus","#203549")],
                      foreground=[("readonly","white"),("focus","white")],
                      bordercolor=[("focus",accent)], background=[("active","#365974")])
        root.option_add("*TCombobox*Listbox.background", "#203549")
        root.option_add("*TCombobox*Listbox.foreground", "white")
        root.option_add("*TCombobox*Listbox.selectBackground", "#146b88")
        style.map("TCheckbutton", background=[("active","#101d2a")])
        style.configure("TLabelframe", borderwidth=0)
        style.configure("TLabelframe", background="#101d2a", foreground="#e1ebf2")
        style.configure("TLabelframe.Label", background="#101d2a", foreground="#a9c5d4")
        style.configure("TCheckbutton", background="#101d2a")
        root.configure(background="#101d2a")
        outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="VectorBench", font=("Segoe UI", 23, "bold")).pack(side="left")
        ttk.Label(header, text=f"SIMULATED DATA   •   127.0.0.1:{port}",
                  foreground="#f2ca75").pack(side="right")
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True, padx=(0, 14))
        tools = ttk.Frame(left)
        tools.pack(fill="x", pady=(0,8))
        self.canvas = tk.Canvas(left, width=350, height=200, bg="#0d1b25", highlightthickness=0)
        self.map = MovingMap(self.canvas, self.place)
        self.mode = ttk.Button(tools, text="Range rings", command=self.change_view)
        self.mode.pack(side="right")
        self.follow = ttk.Button(tools, text="Follow", command=self.map.follow, width=7)
        self.follow.pack(side="right", padx=(0,5))
        for label, step in (("+",1),("−",-1)):
            ttk.Button(tools, text=label, width=2, command=lambda n=step: self.map.scale(n)).pack(
                side="right", padx=(0,5))
        ttk.Button(tools, text="KPAE / Exercises", command=self.show_airport).pack(side="left", padx=(0, 8))
        self.title = ttk.Label(tools, foreground=accent, font=("Segoe UI",11,"bold"))
        self.title.pack(side="left")
        self.canvas.pack(fill="both", expand=True)
        self.hint = ttk.Label(left, foreground="#abc5d6")
        self.hint.pack(anchor="w", pady=(6,0))
        self.live = ttk.Label(left, font=("Consolas", 12), justify="left")
        self.live.pack(anchor="w", pady=10)
        self.radio_status = ttk.Label(left, foreground="#5de5c5", wraplength=535)
        self.radio_status.pack(anchor="w", pady=(0, 8))
        ttk.Label(left, text="Flat terrain  •  Zero wind / variation  •  IAS ≈ GS\nIndicated altitude ≈ MSL",
                  foreground="#a9c5d4").pack(anchor="w")
        controls = ttk.LabelFrame(body, text=" Aircraft controls ", padding=12)
        controls.pack(side="right", fill="y")
        self.entries = {}
        for row, (name, label, _) in enumerate(FIELDS):
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w", pady=2)
            entry = ttk.Entry(controls, width=16, font=("Consolas",11))
            entry.grid(row=row, column=1, padx=(12, 0), sticky="ew", pady=2)
            self.entries[name] = entry
        self.switches = {}
        for row, (name, label) in enumerate((("gear_down", "Gear down"),
                                              ("parking_brake", "Parking brake"),
                                              ("engine_running", "Engine running")), start=len(FIELDS)):
            var = tk.BooleanVar(root)
            ttk.Checkbutton(controls, text=label, variable=var).grid(row=row, columnspan=2, sticky="w")
            self.switches[name] = var
        actions = ttk.Frame(controls)
        actions.grid(row=15, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(actions, text="Apply", style="Accent.TButton", command=self.apply).pack(side="left", fill="x", expand=True)
        ttk.Button(actions, text="Read live", command=self.load_fields).pack(side="left", padx=(6, 0))
        bar = ttk.Frame(outer)
        bar.pack(fill="x", pady=(12, 8))
        self.preset = tk.StringVar(root, "Initial")
        ttk.Combobox(bar, textvariable=self.preset, values=("Initial", "Parked", "Climb", "Cruise", "Final"),
                     state="readonly", width=10).pack(side="left")
        ttk.Button(bar, text="Load preset", command=self.load_preset).pack(side="left", padx=6)
        self.run_button = ttk.Button(bar, text="Run", style="Accent.TButton", command=self.toggle)
        self.run_button.pack(side="left")
        ttk.Button(bar, text="Reset aircraft", command=self.reset).pack(side="left", padx=6)
        self.rate = tk.StringVar(root, "1×")
        ttk.Label(bar, text="Motion speed").pack(side="left", padx=(12, 4))
        rate_selector = ttk.Combobox(bar, textvariable=self.rate, values=("1×", "2×", "4×"), state="readonly",
                                    width=4)
        rate_selector.pack(side="left")
        rate_selector.bind("<<ComboboxSelected>>", lambda _: self.change_rate())
        self.rate_selector = rate_selector
        ttk.Button(bar, text="Diagnostics", command=self.show_diagnostics).pack(side="right")
        self.status = ttk.Label(outer, foreground="#a9c5d4")
        self.status.pack(anchor="w")
        self.load_fields()

        root.update_idletasks()
        root.minsize(max(930,bar.winfo_reqwidth()+36,controls.winfo_reqwidth()+550),
                     controls.winfo_reqheight()+header.winfo_reqheight()+bar.winfo_reqheight()+100)

    def change_view(self):
        self.map.follow()
        self.map.online = not self.map.online
        if not self.map.online:
            for task in self.map.pending.values():
                task.cancel()
            self.map.pending.clear()
        self.mode.configure(text="Range rings" if self.map.online else "Show map")

    def change_rate(self):
        if self.exercise is not None:
            self.rate.set("1×")
        else:
            self.motion.set_rate(int(self.rate.get()[0]))

    def show_airport(self):
        if self.airport_window is None:
            self.airport_window = AirportWindow(self)
        else:
            self.airport_window.window.lift()

    def tune(self, frequency):
        self.aircraft.apply(replace(self.aircraft, com1=frequency))
        self.refresh_radios(force="com1")

    def airport_place(self, along, right):
        self.leave_exercise()
        self.motion.set_running(False)
        self.run_button.configure(text="Run")
        lat, lon = coordinates(along, right)
        self.aircraft.apply(replace(self.aircraft, latitude=lat, longitude=lon,
                                    altitude=ELEVATION, field_elevation=ELEVATION,
                                    speed=0, climb_rate=0, parking_brake=True))
        self.map.follow()
        self.map.track.clear()
        self.load_fields()

    def load_exercise(self, exercise):
        self.motion.set_running(False)
        self.exercise = ExerciseClock(exercise, self.aircraft)
        self.loaded_preset = exercise.name
        self.initial = replace(self.aircraft)
        self.rate.set("1×")
        self.rate_selector.state(["disabled"])
        self.motion.set_rate(1)
        self.reset()

    def leave_exercise(self):
        if self.exercise is not None:
            self.exercise = None
            self.rate_selector.state(["!disabled"])
            self.run_button.configure(text="Run")
            self.load_fields()

    def tick(self):
        now = self.motion.clock()
        if self.exercise is None:
            self.motion.tick()
        else:
            self.exercise.advance(now - self.motion.previous)
            self.motion.previous = now
            if self.exercise.complete:
                self.run_button.configure(text="Run")

    def refresh_radios(self, force=None):
        values = (self.aircraft.com1, self.aircraft.com2, self.aircraft.squawk)
        if values == self.radio_values and not force:
            return
        self.radio_values = values
        for name, value in zip(("com1", "com2", "squawk"), values):
            entry = self.entries[name]
            if name == force or entry.get() == self.baseline[name]:
                entry.delete(0, "end")
                entry.insert(0, str(value))
                self.baseline[name] = entry.get()

    def place(self, lat, lon):
        self.leave_exercise()
        self.motion.tick()
        self.aircraft.apply(replace(self.aircraft, latitude=lat, longitude=lon))
        self.map.follow()
        self.map.track.clear()
        for name, value in (("latitude", lat), ("longitude", lon)):
            self.entries[name].delete(0, "end")
            self.entries[name].insert(0, f"{value:.6f}")
            self.baseline[name] = self.entries[name].get()
        self.canvas.focus_set()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.root.withdraw()
        self.map.pool.shutdown(wait=False, cancel_futures=True)

    def load_fields(self):
        for name, _, converter in FIELDS:
            value = getattr(self.aircraft, name)
            entry = self.entries[name]
            entry.delete(0, "end")
            entry.insert(0, f"{value:.6f}".rstrip("0").rstrip(".") if converter is float else str(value))
        self.baseline = {name: entry.get() for name, entry in self.entries.items()}
        self.switch_baseline = {name: getattr(self.aircraft, name) for name in self.switches}
        for name, var in self.switches.items():
            var.set(getattr(self.aircraft, name))

    def apply(self):
        try:
            values = {name: converter(self.entries[name].get()) for name, _, converter in FIELDS
                      if self.entries[name].get() != self.baseline[name]}
            values.update({name: var.get() for name, var in self.switches.items()
                           if var.get() != self.switch_baseline[name]})
            self.motion.tick()
            self.aircraft.apply(replace(self.aircraft, **values))
            if self.exercise is not None and any(name not in ("com1", "com2", "squawk") for name in values):
                self.leave_exercise()
        except ValueError as exc:
            messagebox.showerror("Invalid aircraft state", str(exc), parent=self.root)
            return
        if "latitude" in values or "longitude" in values:
            self.map.follow()
            self.map.track.clear()
        self.load_fields()

    def toggle(self):
        if self.exercise is not None:
            if self.exercise.complete:
                return
            self.tick()
            self.exercise.running = not self.exercise.running and not self.exercise.complete
            self.run_button.configure(text="Hold" if self.exercise.running else "Run")
            return
        self.motion.set_running(not self.motion.running)
        self.run_button.configure(text="Hold" if self.motion.running else "Run")

    def load_preset(self):
        self.leave_exercise()
        name = self.preset.get()
        self.initial = replace(self.startup) if name == "Initial" else Aircraft.preset(name)
        self.loaded_preset = name
        self.reset()

    def reset(self):
        self.motion.set_running(False)
        self.run_button.configure(text="Run")
        if self.exercise is not None:
            self.exercise.reset()
        else:
            self.aircraft.apply(self.initial)
        self.map.follow()
        self.load_fields()
        self.map.track.clear()

    def show_diagnostics(self):
        defaults = "\n".join(sorted(self.diagnostics.defaults)) or "None"
        unsupported = ", ".join(sorted(self.diagnostics.unsupported)) or "None"
        window = tk.Toplevel(self.root)
        window.title("Protocol diagnostics")
        text = tk.Text(window, width=68, height=26, wrap="word")
        text.pack(fill="both", expand=True, padx=12, pady=12)
        text.insert("1.0", f"Unsupported calls: {unsupported}\n\nSynthetic defaults:\n{defaults}")
        text.configure(state="disabled")

    def render(self):
        a = self.aircraft
        now = time.monotonic()
        state = "GROUND" if a.altitude == a.field_elevation else "AIRBORNE"
        self.title.configure(text=f"{a.callsign}    /    {state}    /    {'RUNNING' if (self.exercise.running if self.exercise else self.motion.running) else 'HELD'}")
        self.follow.state(["disabled"] if self.map.center is None else ["!disabled"])
        self.hint.configure(text="Drag to pan   ·   Scroll to zoom   ·   Right-click to move aircraft"
                            if self.map.online else "North up   ·   Range rings every 2 NM")
        self.live.configure(text=f"{a.latitude:.6f}°  {a.longitude:.6f}°\n"
                                 f"{a.altitude:,.0f} ft MSL  |  {a.altitude-a.field_elevation:,.0f} ft AGL\n"
                                 f"{a.speed:.0f} kt  |  {a.heading % 360:03.0f}°  |  {a.climb_rate:+.0f} ft/min")
        names = ", ".join(self.diagnostics.clients.values()) or "Waiting for client"
        poll = self.diagnostics.last_poll
        age = f"{now-poll:.1f}s ago" if poll is not None and self.diagnostics.clients else "—"
        self.status.configure(text=f"{names}  •  Last poll {age}  •  Preset {self.loaded_preset}  •  "
                                   f"{len(self.diagnostics.unsupported)} unsupported calls  •  "
                                   f"{len(self.diagnostics.defaults)} defaults")
        self.refresh_radios()
        self.radio_status.configure(text=f"COM1 {a.com1:.3f}  ·  COM2 {a.com2:.3f}  ·  XPDR {a.squawk} (mode {a.xpdr_mode})\n"
                                         f"Last client command: {self.diagnostics.last_command}")
        if self.airport_window is not None:
            self.airport_window.render()
        self.map.draw(a)


async def run_panel(aircraft: Aircraft, port: int) -> None:
    diagnostics = Diagnostics()
    root = tk.Tk()
    try:
        server = await start_server(aircraft, port, diagnostics)
    except OSError as exc:
        messagebox.showerror("VectorBench server", str(exc), parent=root)
        root.destroy()
        return
    try:
        async with server:
            panel = Panel(root, aircraft, diagnostics, port)
            try:
                while not panel.closed:
                    panel.tick()
                    panel.render()
                    root.update()
                    await asyncio.sleep(0.05)
            finally:
                panel.close()
    finally:
        root.destroy()
