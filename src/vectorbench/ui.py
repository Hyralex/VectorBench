"""Desktop aircraft control panel."""

import asyncio
import math
import time
import tkinter as tk
from dataclasses import replace
from tkinter import messagebox, ttk

from .aircraft import Aircraft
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
        self.initial = replace(aircraft)
        self.running = False
        self.closed = False
        self.track = []
        self.last_track = 0.0
        root.title("VectorBench | Aircraft simulator")
        root.geometry("980x690")
        root.minsize(830, 650)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background="#18232e", foreground="#e1ebf2", font=("Segoe UI", 10))
        style.configure("TFrame", background="#18232e")
        style.configure("TLabel", background="#18232e")
        style.configure("TButton", padding=7)
        style.configure("TLabelframe", background="#18232e", foreground="#e1ebf2")
        style.configure("TLabelframe.Label", background="#18232e", foreground="#a9c5d4")
        style.configure("TCheckbutton", background="#18232e")
        root.configure(background="#18232e")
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
        self.canvas = tk.Canvas(left, bg="#0d1b25", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.live = ttk.Label(left, font=("Consolas", 12), justify="left")
        self.live.pack(anchor="w", pady=10)
        ttk.Label(left, text="Flat terrain  •  Zero wind / variation  •  IAS ≈ GS",
                  foreground="#a9c5d4").pack(anchor="w")
        controls = ttk.LabelFrame(body, text=" Aircraft controls ", padding=12)
        controls.pack(side="right", fill="y")
        self.entries = {}
        for row, (name, label, _) in enumerate(FIELDS):
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w", pady=3)
            entry = ttk.Entry(controls, width=16)
            entry.grid(row=row, column=1, padx=(12, 0), sticky="ew", pady=3)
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
        ttk.Button(actions, text="Apply", command=self.apply).pack(side="left", fill="x", expand=True)
        ttk.Button(actions, text="Read live", command=self.load_fields).pack(side="left", padx=(6, 0))
        bar = ttk.Frame(outer)
        bar.pack(fill="x", pady=(12, 8))
        self.preset = tk.StringVar(root, "Cruise")
        ttk.Combobox(bar, textvariable=self.preset, values=("Parked", "Climb", "Cruise", "Final"),
                     state="readonly", width=10).pack(side="left")
        ttk.Button(bar, text="Load preset", command=self.load_preset).pack(side="left", padx=6)
        self.run_button = ttk.Button(bar, text="Run", command=self.toggle)
        self.run_button.pack(side="left")
        ttk.Button(bar, text="Reset aircraft", command=self.reset).pack(side="left", padx=6)
        self.rate = tk.StringVar(root, "1")
        ttk.Label(bar, text="Motion speed").pack(side="left", padx=(12, 4))
        ttk.Combobox(bar, textvariable=self.rate, values=("1", "2", "4"), state="readonly",
                     width=4).pack(side="left")
        ttk.Button(bar, text="Diagnostics", command=self.show_diagnostics).pack(side="right")
        self.status = ttk.Label(outer, foreground="#a9c5d4")
        self.status.pack(anchor="w")
        self.load_fields()

    def close(self):
        self.closed = True

    def load_fields(self):
        for name, _, converter in FIELDS:
            value = getattr(self.aircraft, name)
            entry = self.entries[name]
            entry.delete(0, "end")
            entry.insert(0, f"{value:.6f}".rstrip("0").rstrip(".") if converter is float else str(value))
        for name, var in self.switches.items():
            var.set(getattr(self.aircraft, name))

    def apply(self):
        try:
            values = {name: converter(self.entries[name].get()) for name, _, converter in FIELDS}
            values.update({name: var.get() for name, var in self.switches.items()})
            self.aircraft.apply(Aircraft(**values))
        except ValueError as exc:
            messagebox.showerror("Invalid aircraft state", str(exc), parent=self.root)
            return
        self.recenter()

    def recenter(self):
        self.track.clear()

    def toggle(self):
        self.running = not self.running
        self.run_button.configure(text="Hold" if self.running else "Run")

    def load_preset(self):
        self.initial = Aircraft.preset(self.preset.get())
        self.reset()

    def reset(self):
        self.running = False
        self.run_button.configure(text="Run")
        self.aircraft.apply(self.initial)
        self.load_fields()
        self.recenter()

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
        self.live.configure(text=f"{a.callsign}   {'GROUND' if a.altitude == a.field_elevation else 'AIRBORNE'}\n"
                                 f"{a.latitude:.6f}°  {a.longitude:.6f}°\n"
                                 f"{a.altitude:,.0f} ft MSL  |  {a.altitude-a.field_elevation:,.0f} ft AGL\n"
                                 f"{a.speed:.0f} kt  |  {a.heading % 360:03.0f}°  |  {a.climb_rate:+.0f} ft/min")
        names = ", ".join(self.diagnostics.clients.values()) or "Waiting for client"
        poll = self.diagnostics.last_poll
        age = f"{now-poll:.1f}s ago" if poll is not None and self.diagnostics.clients else "—"
        self.status.configure(text=f"{names}  •  Last poll {age}  •  "
                                   f"{len(self.diagnostics.unsupported)} unsupported calls  •  "
                                   f"{len(self.diagnostics.defaults)} defaults")
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        x, y = w / 2, h / 2
        px_per_nm = min(w, h) / 12
        for radius in (2, 4, 6):
            r = radius * px_per_nm
            c.create_oval(x-r, y-r, x+r, y+r, outline="#294552")
            c.create_text(x+5, y-r-8, anchor="w", text=f"{radius} NM", fill="#819bab")
        c.create_text(x, 20, text="N", fill="#b8d5e2", font=("Segoe UI", 12, "bold"))
        c.create_text(12, 12, text="TRACK VIEW", anchor="nw", fill="#819bab")
        if now - self.last_track >= 0.5:
            self.track.append((a.latitude, a.longitude))
            self.track = self.track[-600:]
            self.last_track = now
        def project(lat, lon):
            delta_lon = (lon - a.longitude + 180) % 360 - 180
            return (x + delta_lon * 60 * math.cos(math.radians(a.latitude)) * px_per_nm,
                    y - (lat - a.latitude) * 60 * px_per_nm)
        points = [coordinate for pair in self.track for coordinate in project(*pair)]
        if len(points) >= 4:
            c.create_line(*points, fill="#4daeae", width=2)
        bearing = math.radians(a.heading)
        dx, dy = math.sin(bearing), -math.cos(bearing)
        c.create_polygon(x+dx*19, y+dy*19, x-dx*11-dy*9, y-dy*11+dx*9,
                         x-dx*5, y-dy*5, x-dx*11+dy*9, y-dy*11-dx*9, fill="#75e3d0")


async def run_panel(aircraft: Aircraft, port: int) -> None:
    diagnostics = Diagnostics()
    root = tk.Tk()
    try:
        server = await start_server(aircraft, port, diagnostics)
    except OSError as exc:
        messagebox.showerror("VectorBench server", str(exc), parent=root)
        root.destroy()
        return
    panel = Panel(root, aircraft, diagnostics, port)
    try:
        async with server:
            previous = time.monotonic()
            while not panel.closed:
                now = time.monotonic()
                if panel.running:
                    aircraft.advance((now - previous) * int(panel.rate.get()))
                previous = now
                panel.render()
                root.update()
                await asyncio.sleep(0.05)
    finally:
        root.destroy()
