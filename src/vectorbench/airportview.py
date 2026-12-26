"""Offline runway-up diagram, exercise instruments and interventions."""

import math
import tkinter as tk
from tkinter import ttk, messagebox

from .airport import PACKS, PATHS
from .exercises import exercises_for, ground_route, NM, TAXI, FINAL, GO_AROUND

AQUA = "#5de5c5"
AMBER = "#f2ca75"
MUTED = "#a9c5d4"
BG = "#0b1722"


def duration(seconds):
    minutes, seconds = divmod(max(0, round(seconds)), 60)
    return f"{minutes:02}:{seconds:02}"


def cue(clock):
    """Scheduled cues only. LocalTC owns phase detection and dwell times."""
    script = clock.exercise
    elapsed = clock.elapsed
    if script.name == TAXI.name:
        times = (0, 7, 62.4)
        events = ((5, "Brake release"), (59.4, "Hold short"))
    elif script.name == FINAL.name:
        times = (0, 147, 255)
        events = ((240, "Touchdown"), (252, "Slow rollout"), (262, "Stop"))
    elif script.name == GO_AROUND.name:
        times = (0, 147, 213)
        events = ((210, "Go around"),)
    else:
        times, events = (0,), ()
    phase = next(label for t, label in reversed(list(zip(times, script.expected))) if elapsed >= t)
    when, event = next(((t, name) for t, name in events if t > elapsed),
                       (script.waypoints[-1].seconds, "Finish"))
    return phase, f"{event} in {duration(when - elapsed)}" if not clock.complete else "Complete"


class AirportWindow:
    def __init__(self, panel):
        self.panel = panel
        self.window = ttk.Frame(panel.root)
        self.window.pack(fill="both", expand=True)
        self.pack = panel.pack
        self.active = None
        self.background = None

        self.view = tk.StringVar(self.window, "Auto")
        self.airport = tk.StringVar(self.window, self.pack.icao)
        self.choice = tk.StringVar(self.window)
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        header = ttk.Frame(frame)
        header.grid(row=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(header, text="←  Flight", command=self.close).pack(side="left", padx=(0, 8))
        select = ttk.Combobox(header, textvariable=self.airport, values=tuple(PACKS), state="readonly", width=7)
        select.pack(side="left")
        select.bind("<<ComboboxSelected>>", self.change_pack)
        ttk.Label(header, text="SYNTHETIC AIRPORT", foreground=AMBER, font=("Segoe UI", 11, "bold")).pack(
            side="left", padx=10)
        ttk.Combobox(header, textvariable=self.view, values=("Auto", "Airport", "Approach"),
                     state="readonly", width=11).pack(side="right")
        ttk.Label(header, text="Diagram").pack(side="right", padx=6)
        self.canvas = tk.Canvas(frame, width=380, height=370, bg=BG, highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Button-1>", self.place)
        side = ttk.Frame(frame, padding=(14, 0, 0, 0))
        side.grid(row=1, column=1, sticky="nsew")
        side.columnconfigure(0, weight=1, uniform="side")
        side.columnconfigure(1, weight=1, uniform="side")
        self.selector = ttk.Combobox(side, textvariable=self.choice, state="readonly", width=36)
        self.selector.grid(row=0, column=0, sticky="ew", columnspan=2)
        self.selector.bind("<<ComboboxSelected>>", lambda _: self.describe())
        self.description = ttk.Label(side, foreground=MUTED, wraplength=365, justify="left")
        self.description.grid(row=1, columnspan=2, sticky="w", pady=(5, 7))

        def button(row, column, text, action, accent=False):
            b = ttk.Button(side, text=text, command=action, padding=(5, 3), style="Accent.TButton" if accent else "TButton")
            b.grid(row=row, column=column, sticky="ew", pady=2, padx=(0, 4) if not column else (4, 0))
            return b

        button(2, 0, "Load exercise", self.load, True)
        button(2, 1, "Reset aircraft", panel.reset)
        self.progress = ttk.Label(side, foreground=AQUA, font=("Segoe UI", 11, "bold"))
        self.progress.grid(row=3, columnspan=2, sticky="w", pady=(10, 4))
        self.timeline = tk.Canvas(side, height=8, width=240, bg="#324756", highlightthickness=0)
        self.timeline.grid(row=4, columnspan=2, sticky="ew")
        self.clock = ttk.Label(side)
        self.clock.grid(row=5, columnspan=2, sticky="w", pady=4)
        self.metrics = ttk.Label(side, font=("Consolas", 10))
        self.metrics.grid(row=6, columnspan=2, sticky="w")
        self.phase = ttk.Label(side, foreground=AMBER)
        self.phase.grid(row=7, columnspan=2, sticky="w", pady=(4, 7))
        self.run_button = button(8, 0, "Run", panel.toggle, True)
        button(8, 1, "Manual control", panel.leave_exercise)
        self.go = button(9, 0, "Go around now", panel.go_around)
        self.guide = button(9, 1, "Guided flight", self.engage)
        self.stop = button(10, 0, "Stop aircraft", panel.stop_ground)
        self.resume = button(10, 1, "Resume taxi", panel.resume_ground)
        self.lineup = button(11, 0, "Enter runway", lambda: self.route(False))
        self.exit = button(11, 1, "Exit runway", lambda: self.route(True))
        ttk.Label(side, text="Tune COM1", foreground=MUTED).grid(row=12, columnspan=2, sticky="w", pady=(8, 2))
        services = ("ATIS", "Ground", "Tower", "Approach")
        self.radios = {name: button(13 + i // 2, i % 2, name, lambda s=name: panel.tune(self.pack.frequency(s)))
                       for i, name in enumerate(services)}
        self.hint = ttk.Label(frame, foreground=MUTED)
        self.hint.grid(row=2, columnspan=2, sticky="w", pady=(8, 0))
        self.refresh()
        self.window.update_idletasks()

    def close(self):
        self.panel.airport_window = None
        self.window.destroy()
        self.panel.outer.pack(fill="both", expand=True)

    def change_pack(self, event):
        if self.airport.get() != self.panel.pack.icao:
            self.panel.change_pack(self.airport.get())
        self.refresh()

    def refresh(self):
        self.pack = self.panel.pack
        self.airport.set(self.pack.icao)
        self.exercises = exercises_for(self.pack)
        self.selector.configure(values=tuple(self.exercises))
        self.active = self.panel.exercise
        name = self.active.exercise.name if self.active else None
        if name not in self.exercises and self.panel.original:
            name = self.panel.original.name
        self.choice.set(name if name in self.exercises else next(iter(self.exercises)))
        for service, control in self.radios.items():
            control.configure(text=f"{service} {self.pack.frequency(service):.3f}")
        self.describe()

    def load(self):
        self.panel.load_exercise(self.exercises[self.choice.get()])
        self.view.set("Auto")
        self.refresh()

    def describe(self):
        exercise = self.exercises[self.choice.get()]
        self.description.configure(text=f"COM1 {exercise.frequency:.3f} MHz  ·  RWY {self.pack.runway}\n"
                                   f"{' → '.join(exercise.expected)}\n"
                                   "Load, start a fresh LocalTC session, then Run.")

    def engage(self):
        try:
            self.panel.engage()
            self.panel.tabs.select(self.panel.deck)
        except ValueError as exc:
            messagebox.showinfo("Guided flight", str(exc), parent=self.window)

    def route(self, exit_runway):
        try:
            self.panel.intervene(ground_route(self.panel.aircraft, exit_runway))
        except ValueError as exc:
            messagebox.showinfo("Ground route", str(exc), parent=self.window)

    def approach_view(self):
        if self.view.get() != "Auto":
            return self.view.get() == "Approach"
        a = self.panel.aircraft
        along, _ = self.pack.local_position(a.latitude, a.longitude)
        return along < self.pack.threshold - 50

    def transform(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        low = self.pack.threshold - (5.2 * NM if self.approach_view() else 100)
        high = -self.pack.threshold + 100
        sx = max(.001, (width - 50) / 600)
        sy = max(.001, (height - 100) / (high - low))
        return width / 2 - 100 * sx, 60 + high * sy, sx, sy

    def place(self, event):
        cx, cy, sx, sy = self.transform()
        along, right = (cy - event.y) / sy, (event.x - cx) / sx
        if abs(along) <= self.pack.length / 2 + 50 and -100 <= right <= 400:
            self.panel.airport_place(along, right)

    def draw_background(self, point, approach):
        c, pack = self.canvas, self.pack
        c.delete("all")
        c.create_text(12, 12, text=f"RWY {pack.runway} ↑   {pack.heading:03.0f}° true   ·   {pack.elevation:,.0f} ft MSL",
                      anchor="nw", fill=MUTED, font=("Segoe UI", 10, "bold"))
        c.create_text(12, 33, text="Cross-field scale exaggerated", anchor="nw", fill=MUTED)
        x1, y1 = point(pack.threshold, -pack.width / 2)
        x2, y2 = point(-pack.threshold, pack.width / 2)
        c.create_rectangle(x1, y2, x2, y1, fill="#52687a", outline="#b7d3df")
        c.create_line(*point(pack.threshold, 0), *point(-pack.threshold, 0), fill="white", dash=(8, 9))
        points = pack.points
        for kind, start, end, _ in PATHS:
            if kind != 2:
                target = pack.parking if kind == 3 else points[end][:2]
                c.create_line(*point(*points[start][:2]), *point(*target), fill="#cd9e48", width=3)
        for along, right, kind in points:
            if kind == 2:
                x, y = point(along, right)
                c.create_line(x, y - 6, x, y + 6, fill=AMBER, width=4)
        x, y = point(*pack.parking)
        c.create_oval(x-5, y-5, x+5, y+5, fill="#7eb5d0", outline="")
        c.create_text(x, y+16, text="P1", fill=MUTED)
        for along, label in ((pack.threshold, pack.runway), (-pack.threshold, pack.reciprocal)):
            x, y = point(along, -pack.width / 2)
            c.create_text(x-10, y, text=label, anchor="e", fill="white", font=("Segoe UI", 11, "bold"))
        for i, along in enumerate(pack.intersections, 1):
            x, y = point(along, 150)
            c.create_text(x+8, y-10, text=f"A{i}", fill=AMBER, anchor="w")
        if approach:
            c.create_line(*point(pack.threshold, 0), *point(pack.threshold - 5 * NM, 0),
                          fill="#7896af", dash=(4, 6), width=2)
            for mile in range(1, 6):
                x, y = point(pack.threshold - mile * NM, 0)
                c.create_line(x - 15, y, x + 15, y, fill=MUTED)
                c.create_text(x - 24, y, text=f"{mile} NM", anchor="e", fill=MUTED)
        if self.panel.exercise:
            path = [point(p.along, p.right) for p in self.panel.exercise.exercise.waypoints]
            c.create_line(*path, fill="#79cfff", width=2, dash=(6, 4))

    def draw_aircraft(self, point, along, right):
        c, a = self.canvas, self.panel.aircraft
        c.delete("live")
        x, y = point(along, right)
        if not (0 < x < c.winfo_width() and 0 < y < c.winfo_height()):
            c.create_text(12, c.winfo_height()-16, text="Aircraft outside diagram", fill=AMBER,
                          anchor="w", tags="live")
            return
        trail = [point(*self.pack.local_position(*p)) for p in self.panel.map.track[-60:]]
        if trail:
            c.create_line(*trail, (x, y), fill="#318d89", width=3, tags="live")
        if self.panel.guidance:
            target = math.radians(self.panel.guidance.heading - self.pack.heading)
            c.create_line(x, y, x + 95 * math.sin(target), y - 95 * math.cos(target),
                          fill="#56ecff", dash=(6, 5), width=2, tags="live")
        angle = math.radians(a.heading - self.pack.heading)
        sin, cos = math.sin(angle), math.cos(angle)
        vertices = [(x + u*cos - v*sin, y + u*sin + v*cos)
                    for u, v in ((0, -13), (10, 10), (0, 6), (-10, 10))]
        c.create_polygon(*vertices, fill=AQUA, outline=BG, width=2, tags="live")
        left = x > c.winfo_width() - 100
        c.create_text(x + (-16 if left else 16), y + 13, text=a.callsign, anchor="e" if left else "w",
                      fill=AQUA, tags="live")

    def render(self):
        panel = self.panel
        a, clock = panel.aircraft, panel.exercise
        if self.pack != panel.pack or (clock and clock != self.active):
            self.refresh()
        self.active = clock
        along, right = self.pack.local_position(a.latitude, a.longitude)
        cx, cy, sx, sy = self.transform()

        def point(forward, across):
            return cx + across * sx, cy - forward * sy

        approach = self.approach_view()
        layout = self.pack, approach, cx, cy, sx, sy, clock
        if self.background != layout:
            self.draw_background(point, approach)
            self.background = layout
        self.draw_aircraft(point, along, right)
        ground = a.altitude == a.field_elevation
        runway = bool(a.values()["ON ANY RUNWAY"])
        stopped = panel.ground_stopped
        for button, enabled in ((self.guide, not ground and not panel.guidance), (self.go, not ground),
                                (self.stop, ground and a.speed > 0 and not stopped), (self.resume, stopped),
                                (self.exit, runway), (self.lineup, ground and not runway)):
            button.state(["!disabled" if enabled else "disabled"])
        running = clock.running if clock else panel.motion.running
        self.run_button.configure(text="Replay" if clock and clock.complete else "Hold" if running else "Run")
        self.run_button.state(["disabled"] if stopped else ["!disabled"])
        status = "Stopped" if stopped else "Running" if running else "Held"
        self.timeline.delete("all")
        if clock:
            total = clock.exercise.waypoints[-1].seconds
            if clock.complete:
                status = "Complete"
            self.progress.configure(text=f"{clock.exercise.name}  ·  {status}")
            width = self.timeline.winfo_width()
            self.timeline.create_rectangle(0, 0, width * clock.elapsed / total, 8, fill=AQUA, outline="")
            for p in clock.exercise.waypoints[1:-1]:
                x = width * p.seconds / total
                self.timeline.create_line(x, 0, x, 8, fill=AMBER, width=2)
            phase, event = cue(clock)
            self.clock.configure(text=f"{duration(clock.elapsed)} / {duration(total)}   ·   {event}")
            self.phase.configure(text=f"Expected phase (est.)   {phase}")
        else:
            self.progress.configure(text=f"{'Guided flight' if panel.guidance else 'Manual aircraft control'}  ·  {status}")
            self.clock.configure(text="Select and load an exercise to begin.")
            self.phase.configure(text="On runway" if runway else "On ground" if ground else "Airborne")
        remaining = self.pack.threshold - along
        distance = f"{abs(remaining)/NM:.2f} NM {'to' if remaining >= 0 else 'past'} threshold"
        self.metrics.configure(text=f"{distance}  ·  {a.altitude-a.field_elevation:.0f} ft AGL\n"
                                    f"{a.speed:.0f} kt   {a.climb_rate:+.0f} ft/min   COM1 {a.com1:.3f}")
        self.hint.configure(text="Click the airport to park.  ·  Reset restores the loaded start.  ·  Changing airport resets position.")
