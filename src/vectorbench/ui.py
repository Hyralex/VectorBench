"""Desktop aircraft control panel."""

import asyncio
from .mapview import MovingMap
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .aircraft import Aircraft
from .airportview import AirportWindow
from .deck import Deck
from .groundview import GroundView
from .simulation import Simulation
from .scenarios import Scenario
from .server import Diagnostics, start_server


FIELDS = (
    ("latitude", "Latitude (°)", float), ("longitude", "Longitude (°)", float),
    ("altitude", "Altitude MSL (ft)", float), ("field_elevation", "Field elevation (ft)", float),
    ("heading", "True heading (°)", float), ("speed", "Groundspeed (kt)", float),
    ("climb_rate", "Vertical speed (ft/min)", float), ("callsign", "Callsign", str),
    ("com1", "COM1 (MHz)", float), ("com2", "COM2 (MHz)", float),
    ("squawk", "Squawk", str), ("flaps", "Flaps (0–3)", int),
)


class Panel(Simulation):
    def __init__(self, root: tk.Tk, aircraft: Aircraft, diagnostics: Diagnostics, port: int):
        self.root = root
        super().__init__(aircraft, diagnostics)
        self.seen_generation = 0
        self.airport_window = None
        self.history_window = None
        self.history_last = None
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
        outer = self.outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 12))
        ttk.Button(header, text="←  Ground", style="Accent.TButton", command=self.show_ground).pack(side="left")
        ttk.Label(header, text=f"SIMULATED DATA   •   127.0.0.1:{port}",
                  foreground="#f2ca75").pack(side="right")
        for label, callback in (("Save", self.save_scenario), ("Open", self.open_scenario),
                                ("History", self.show_history)):
            ttk.Button(header, text=label, command=callback, width=7).pack(side="left", padx=(8, 0))
        self.traffic_var = tk.BooleanVar(root)
        ttk.Checkbutton(header, text="Traffic", variable=self.traffic_var,
                        command=self.toggle_traffic).pack(side="left", padx=8)
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True, padx=(0, 14))
        tools = ttk.Frame(left)
        tools.pack(fill="x", pady=(0,8))
        self.canvas = tk.Canvas(left, width=350, height=200, bg="#0d1b25", highlightthickness=0)
        self.map = MovingMap(self.canvas, self.place, self.fly_heading)
        self.view_button = ttk.Button(tools, text="Range rings", command=self.change_view)
        self.view_button.pack(side="right")
        self.follow = ttk.Button(tools, text="Follow", command=self.map.follow, width=7)
        self.follow.pack(side="right", padx=(0,5))
        for label, step in (("+",1),("−",-1)):
            ttk.Button(tools, text=label, width=2, command=lambda n=step: self.map.scale(n)).pack(
                side="right", padx=(0,5))
        ttk.Button(tools, text="Exercises", command=self.show_airport).pack(side="left", padx=(0, 8))
        self.title = ttk.Label(left, foreground=accent, font=("Segoe UI",11,"bold"))
        self.title.pack(anchor="w", pady=(0, 5))
        self.canvas.pack(fill="both", expand=True)
        self.hint = ttk.Label(left, foreground="#abc5d6")
        self.hint.pack(anchor="w", pady=(6,0))
        self.live = ttk.Label(left, font=("Consolas", 12), justify="left")
        self.live.pack(anchor="w", pady=10)
        self.radio_status = ttk.Label(left, foreground="#5de5c5", wraplength=535)
        self.radio_status.pack(anchor="w", pady=(0, 8))
        self.notice_label = ttk.Label(left, foreground="#f2ca75", wraplength=500)
        self.notice_label.pack(anchor="w")
        style.configure("TNotebook", background="#101d2a", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(18, 6), background="#203549", foreground="#bdd1de")
        style.map("TNotebook.Tab", background=[("selected", "#30536a")],
                  foreground=[("selected", accent)])
        self.tabs = ttk.Notebook(body, width=410)
        self.tabs.pack(side="right", fill="y")
        self.deck = Deck(self.tabs, self)
        controls = ttk.Frame(self.tabs, padding=6)
        controls.columnconfigure(1, weight=1)
        style.configure("Setup.TEntry", padding=(4, 2))
        self.tabs.add(self.deck, text="Flight")
        self.tabs.add(controls, text="Setup")
        self.tabs.select(controls)
        self.entries = {}
        for row, (name, label, _) in enumerate(FIELDS):
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w", pady=1)
            entry = ttk.Entry(controls, style="Setup.TEntry", width=14, font=("Consolas",10))
            entry.grid(row=row, column=1, padx=(12, 0), sticky="ew", pady=1)
            self.entries[name] = entry
        switches = ttk.Frame(controls)
        switches.grid(row=12, columnspan=2, sticky="w", pady=3)
        self.switches = {}
        for row, (name, label) in enumerate((("gear_down", "Gear down"),
                                              ("parking_brake", "Parking brake"),
                                              ("engine_running", "Engine")), start=0):
            var = tk.BooleanVar(root)
            ttk.Checkbutton(switches, text=label, variable=var).grid(row=0, column=row, sticky="w", padx=2)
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
        root.minsize(max(980, bar.winfo_reqwidth()+36, header.winfo_reqwidth()+36),
                     max(self.deck.winfo_reqheight(), controls.winfo_reqheight()) + header.winfo_reqheight()+bar.winfo_reqheight()+126)

        self.ground = GroundView(root, diagnostics, self.show_flight)
        self.show_ground()

    def show_ground(self):
        self.motion.set_running(False)
        self._running(False)
        if self.airport_window:
            self.airport_window.close()
        self.outer.pack_forget()
        self.ground.activate()

    def show_flight(self):
        self.ground.deactivate()
        self.motion.previous = self.motion.clock()
        self.outer.pack(fill="both", expand=True)
        self.canvas.focus_set()

    def tick(self):
        if self.ground.active:
            self.ground.tick()
        else:
            super().tick()

    def change_view(self):
        self.map.follow()
        self.map.online = not self.map.online
        if not self.map.online:
            for task in self.map.pending.values():
                task.cancel()
            self.map.pending.clear()
        self.view_button.configure(text="Range rings" if self.map.online else "Show map")

    def change_rate(self):
        if self.exercise is not None:
            self.rate.set("1×")
        else:
            self.motion.set_rate(int(self.rate.get()[0]))

    def show_airport(self):
        if self.airport_window is None:
            self.outer.pack_forget()
            self.airport_window = AirportWindow(self)
        else:
            self.airport_window.window.lift()

    def toggle_traffic(self):
        self.tick()
        self.set_traffic(self.traffic_var.get())

    def save_scenario(self):
        self.tick()
        self._running(False)
        try:
            snapshot = Scenario.capture(self)
            path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json",
                                                filetypes=[("VectorBench scenario", "*.json")])
            if path:
                snapshot.save(path)
                self.announce(f"Saved {Path(path).name} · held")
        except (OSError, ValueError) as error:
            messagebox.showerror("Save scenario", str(error), parent=self.root)

    def open_scenario(self):
        self.tick()
        self._running(False)
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("VectorBench scenario", "*.json")])
        if path:
            try:
                Scenario.read(path).load(self, Path(path).name)
                if self.guidance or any(e["action"] == "guided" for e in self.events):
                    self.tabs.select(self.deck)
                if self.exercise:
                    self.show_airport()
            except (OSError, ValueError, RecursionError) as error:
                messagebox.showerror("Open scenario", str(error), parent=self.root)

    def tune(self, frequency):
        self.tick()
        self.command("com1", frequency)
        self.refresh_fields("com1")

    def airport_place(self, along, right):
        self.leave_exercise()
        lat, lon = self.pack.coordinates(along, right)
        self.aircraft.apply(replace(self.aircraft, latitude=lat, longitude=lon,
                                    altitude=self.pack.elevation, field_elevation=self.pack.elevation,
                                    speed=0, climb_rate=0, parking_brake=True))
        self.initial = replace(self.aircraft)

    def engage(self):
        super().engage()
        self.tabs.select(self.deck)
        if self.airport_window:
            self.airport_window.close()

    def fly_heading(self, lat, lon):
        from .mapview import bearing
        try:
            self.engage()
            self.select("heading", bearing(self.aircraft, lat, lon))
            self.tabs.select(self.deck)
        except ValueError as error:
            self.announce(str(error))

    def go_around(self):
        try:
            self.engage()
            self.select("speed", 90)
            self.select("altitude", min(60000, self.aircraft.altitude + 1000))
            self.select("climb_rate", 1200)
            self.tabs.select(self.deck)
            self._running(True)
            self.announce("Go-around · Guided · +1,000 ft")
        except ValueError as error:
            self.announce(str(error))

    def place(self, lat, lon):
        self.tick()
        if self.exercise or self.stopped:
            self.leave_exercise()
        self.aircraft.apply(replace(self.aircraft, latitude=lat, longitude=lon))
        self.map.follow()
        self.map.track.clear()
        self.refresh_fields("latitude", "longitude")
        self.canvas.focus_set()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.root.withdraw()
        self.map.pool.shutdown(wait=False, cancel_futures=True)
        self.ground.map.pool.shutdown(wait=False, cancel_futures=True)
        self.ground.worker.shutdown(wait=False, cancel_futures=True)
        self.ground.route.close()

    def load_fields(self):
        self.baseline = {}
        self.switch_baseline = {}
        self.refresh_fields(*self.entries, *self.switches)

    def refresh_fields(self, *force):
        focus = str(self.root.tk.call("focus"))
        for name, _, converter in FIELDS:
            entry = self.entries[name]
            if name not in force and (focus == str(entry) or entry.get() != self.baseline[name]):
                continue
            value = getattr(self.aircraft, name)
            label = f"{value:.6f}".rstrip("0").rstrip(".") if converter is float else str(value)
            if entry.get() != label:
                entry.delete(0, "end")
                entry.insert(0, label)
            self.baseline[name] = label
        for name, var in self.switches.items():
            if name in force or var.get() == self.switch_baseline[name]:
                value = getattr(self.aircraft, name)
                if var.get() != value:
                    var.set(value)
                self.switch_baseline[name] = value

    def apply(self):
        self.tick()
        try:
            values = {name: converter(self.entries[name].get()) for name, _, converter in FIELDS
                      if self.entries[name].get() != self.baseline[name]}
            values.update({name: var.get() for name, var in self.switches.items()
                           if var.get() != self.switch_baseline[name]})
            if values.keys() & {"latitude","longitude","heading","altitude","speed","climb_rate","field_elevation"}:
                if self.motion.running or self.guidance or self.exercise:
                    raise ValueError("Hold and select Direct before editing position or motion.")
            if self.guidance and values.get("engine_running") is False:
                raise ValueError("Select Direct before shutting down the engine.")
            self.aircraft.apply(replace(self.aircraft, **values))
            if (self.exercise or self.ground_stopped) and values.keys() - {"com1", "com2", "squawk"}:
                self._manual()
        except ValueError as exc:
            messagebox.showerror("Invalid aircraft state", str(exc), parent=self.root)
            return
        if "latitude" in values or "longitude" in values:
            self.map.follow()
            self.map.track.clear()
        if values:
            self.announce("Applied " + ", ".join(f"{k}={v}" for k, v in values.items()))
        self.load_fields()

    def load_preset(self):
        name = self.preset.get()
        self.load_initial(name, self.preset_state(name))

    def show_history(self):
        if self.history_window and self.history_window.winfo_exists():
            self.history_window.lift()
            return
        self.history_window = tk.Toplevel(self.root)
        self.history_window.title("VectorBench | Command and aircraft history")
        self.history = tk.Text(self.history_window, width=76, height=24, wrap="word",
                               bg="#101d2a", fg="white", font=("Consolas", 11), padx=12, pady=12)
        self.history.pack(fill="both", expand=True)
        for kind, colour in (("accepted", "#5de5c5"), ("rejected", "#ff897b"), ("state", "#b4d8ff")):
            self.history.tag_configure(kind, foreground=colour)
        self.history_last = None
        self.render_history()

    def render_history(self):
        if not self.history_window or not self.history_window.winfo_exists():
            return
        entries = tuple(self.diagnostics.history)
        if self.history_last != entries:
            self.history_last = entries
            self.history.configure(state="normal")
            self.history.delete("1.0", "end")
            for stamp, kind, message in reversed(entries):
                self.history.insert("end", f"{stamp}  {kind:9}  {message}\n", kind)
            self.history.configure(state="disabled")

    def show_diagnostics(self):
        defaults = "\n".join(sorted(self.diagnostics.defaults)) or "None"
        unsupported = ", ".join(sorted(self.diagnostics.unsupported)) or "None"
        window = tk.Toplevel(self.root)
        window.title("Protocol diagnostics")
        text = tk.Text(window, width=68, height=26, wrap="word")
        text.pack(fill="both", expand=True, padx=12, pady=12)
        text.insert("1.0", f"Input enumerations (no cockpit events): {self.diagnostics.input_enumerations}\nUnsupported calls: {unsupported}\n\nSynthetic defaults:\n{defaults}")
        text.configure(state="disabled")

    def render(self):
        if self.ground.active:
            self.ground.render()
            return
        a = self.aircraft
        now = time.monotonic()
        state = "GROUND" if a.altitude == a.field_elevation else "AIRBORNE"
        if self.generation != self.seen_generation:
            self.seen_generation = self.generation
            self.map.follow()
            self.map.track.clear()
            self.load_fields()
        self.rate_selector.state(["disabled"] if self.exercise else ["!disabled"])
        if self.rate.get() != f"{self.motion.rate}×":
            self.rate.set(f"{self.motion.rate}×")
        self.run_button.state(["disabled"] if self.ground_stopped else ["!disabled"])
        self.run_button.configure(text="Replay" if self.exercise and self.exercise.complete
                                  else "Hold" if self.motion.running else "Run")
        self.traffic_var.set(bool(self.diagnostics.traffic))
        self.title.configure(text=f"{self.pack.icao}   /   {self.mode}   /   {a.callsign}    /    {state}    /    {'RUNNING' if self.motion.running else 'HELD'}")
        self.follow.state(["disabled"] if self.map.center is None else ["!disabled"])
        self.hint.configure(text="Drag to pan   ·   Scroll to zoom   ·   Right-click to move aircraft"
                            if self.map.online else "North up   ·   Range rings every 2 NM")
        self.live.configure(text=f"{a.latitude:.6f}°  {a.longitude:.6f}°\n"
                                 f"{a.altitude:,.0f} ft MSL  |  {a.altitude-a.field_elevation:,.0f} ft AGL\n"
                                 f"{a.speed:.0f} kt  |  {a.heading % 360:03.0f}°  |  {a.climb_rate:+.0f} ft/min")
        names = ", ".join(self.diagnostics.clients.values()) or "Waiting for client"
        poll = self.diagnostics.last_poll
        age = f"{now-poll:.1f}s ago" if poll is not None and self.diagnostics.clients else "—"
        self.status.configure(text=f"{names}  •  Last poll {age}  •  Reset to {self.loaded_preset}  •  "
                                   f"{len(self.diagnostics.unsupported)} unsupported calls  •  "
                                   f"{len(self.diagnostics.defaults)} defaults")
        self.refresh_fields()
        self.notice_label.configure(text=self.notice)
        self.render_history()
        self.deck.render()
        xpdr = ("OFF", "STBY", "TEST", "ON", "ALT", "GROUND")[a.xpdr_mode]
        ident = " · IDENT" if a.xpdr_ident else ""
        def radio(index, frequency):
            service = next((label for _, value, label in self.pack.frequencies if frequency == value), "")
            return f"COM{index} {frequency:.3f} {service}".rstrip() + ("  TX" if a.tx_radio == index else "")
        self.radio_status.configure(text=f"{radio(1, a.com1)}   ·   {radio(2, a.com2)}\n"
                                         f"XPDR {a.squawk} {xpdr}{ident}   ·   "
                                         f"Last client command: {self.diagnostics.last_command}")
        if self.airport_window is not None:
            self.airport_window.render()
        else:
            self.map.draw(a, self.guidance, self.diagnostics.traffic)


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
                    start = time.monotonic()
                    panel.tick()
                    panel.render()
                    root.update()
                    period = .025 if panel.ground.active else .05
                    await asyncio.sleep(max(.001, period - (time.monotonic()-start)))
            finally:
                panel.close()
    finally:
        root.destroy()
