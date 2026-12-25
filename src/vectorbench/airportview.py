"""Offline, runway-up synthetic airport diagram and exercise controls."""

import tkinter as tk
from tkinter import ttk

from .airport import (FREQUENCIES, LENGTH, PARKING, PATHS, POINTS, WIDTH,
                      local_position)
from .exercises import EXERCISES


class AirportWindow:
    def __init__(self, panel):
        self.panel = panel
        self.window = tk.Toplevel(panel.root)
        self.window.title("KPAE | Synthetic airport and exercises")
        self.window.geometry("690x650")
        self.window.minsize(600, 540)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="KPAE  ·  SYNTHETIC TRAINING AIRPORT", font=("Segoe UI", 14, "bold"),
                  foreground="#f2ca75").pack(anchor="w")
        self.canvas = tk.Canvas(frame, bg="#101d2a", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, pady=8)
        self.canvas.bind("<Button-1>", self.place)
        ttk.Label(frame, text="Click the runway, taxiway or parking diagram to place aircraft on the ground.",
                  wraplength=600).pack(anchor="w")
        radio = ttk.Frame(frame)
        radio.pack(fill="x", pady=8)
        ttk.Label(radio, text="Tune COM1").pack(side="left")
        for kind, mhz, name in FREQUENCIES:
            if kind in (1, 5, 6, 8):
                ttk.Button(radio, text=f"{name} {mhz:.3f}", command=lambda f=mhz: panel.tune(f)).pack(side="left", padx=3)
        controls = ttk.Frame(frame)
        controls.pack(fill="x", pady=4)
        self.choice = tk.StringVar(self.window, next(iter(EXERCISES)))
        selector = ttk.Combobox(controls, textvariable=self.choice, values=tuple(EXERCISES), state="readonly", width=26)
        selector.pack(side="left")
        selector.bind("<<ComboboxSelected>>", lambda _: self.describe())
        ttk.Button(controls, text="Load exercise", command=self.load, style="Accent.TButton").pack(side="left", padx=6)
        ttk.Button(controls, text="Manual control", command=panel.leave_exercise).pack(side="left")
        self.description = ttk.Label(frame, wraplength=610, justify="left")
        self.description.pack(anchor="w", pady=4)
        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=4)
        self.run_button = ttk.Button(actions, text="Run", command=panel.toggle)
        self.run_button.pack(side="left")
        ttk.Button(actions, text="Reset aircraft", command=panel.reset).pack(side="left", padx=6)
        self.progress = ttk.Label(actions, foreground="#5de5c5")
        self.progress.pack(side="left", padx=6)
        self.describe()

    def close(self):
        self.panel.airport_window = None
        self.window.destroy()

    def load(self):
        self.panel.load_exercise(EXERCISES[self.choice.get()])

    def describe(self):
        exercise = EXERCISES[self.choice.get()]
        self.description.configure(text=f"COM1 {exercise.frequency:.3f} MHz  ·  Expected: {' → '.join(exercise.expected)}\n"
                                   "Load while held, start a fresh LocalTC session, then press Run. "
                                   "Reset aircraft restores the exercise to the beginning.")

    def transform(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        scale_x = max(.001, (width - 90) / 650)
        scale_y = max(.001, (height - 60) / (LENGTH + 200))
        return width / 2 - 120 * scale_x, height / 2, scale_x, scale_y

    def place(self, event):
        cx, cy, scale_x, scale_y = self.transform()
        along, right = (cy - event.y) / scale_y, (event.x - cx) / scale_x
        if abs(along) <= LENGTH / 2 + 100 and -100 <= right <= 480:
            self.panel.airport_place(along, right)

    def render(self):
        canvas = self.canvas
        cx, cy, scale_x, scale_y = self.transform()
        def point(along, right):
            return cx + right * scale_x, cy - along * scale_y
        canvas.delete("all")
        x1, y1 = point(-LENGTH / 2, -WIDTH / 2)
        x2, y2 = point(LENGTH / 2, WIDTH / 2)
        canvas.create_rectangle(x1, y2, x2, y1, fill="#647887", outline="#d0dbe1")
        canvas.create_line(*point(-LENGTH / 2, 0), *point(LENGTH / 2, 0), fill="white", dash=(8, 9))
        for kind, start, end, _ in PATHS:
            if kind == 2:
                continue
            target = PARKING if kind == 3 else POINTS[end][:2]
            canvas.create_line(*point(*POINTS[start][:2]), *point(*target), fill="#e9bc57", width=3)
        for along, right, kind in POINTS:
            if kind == 2:
                x, y = point(along, right)
                canvas.create_line(x, y - 6, x, y + 6, fill="#ffcc53", width=4)
        x, y = point(*PARKING)
        canvas.create_oval(x-5, y-5, x+5, y+5, fill="#7eb5d0", outline="")
        canvas.create_text(x + 12, y, text="PARKING 1", anchor="w", fill="#b7d3df")
        for along, label in ((-LENGTH / 2, "34L"), (LENGTH / 2, "16R")):
            x, y = point(along, 0)
            canvas.create_text(x-15, y, text=label, anchor="e", fill="white", font=("Segoe UI", 11, "bold"))
        for along, label in ((-1250, "A1"), (0, "A2"), (1250, "A3")):
            x, y = point(along, 150)
            canvas.create_text(x+8, y-8, text=label, fill="#f2ca75", anchor="w")
        canvas.create_text(12, 12, text="Runway up (340° true)\nElevation 606 ft\nCross-field scale exaggerated", anchor="nw", fill="#b7d3df")
        aircraft = self.panel.aircraft
        along, right = local_position(aircraft.latitude, aircraft.longitude)
        x, y = point(along, right)
        if 0 < x < canvas.winfo_width() and 0 < y < canvas.winfo_height():
            canvas.create_oval(x-6, y-6, x+6, y+6, fill="#5de5c5", outline="white")
            canvas.create_text(x+11, y+12, text=aircraft.callsign, anchor="w", fill="#5de5c5")
        exercise = self.panel.exercise
        if exercise:
            self.run_button.configure(text="Hold" if exercise.running else "Run")
            self.run_button.state(["disabled"] if exercise.complete else ["!disabled"])
            status = "Complete" if exercise.complete else "Running" if exercise.running else "Held"
            self.progress.configure(text=f"{exercise.exercise.name}  ·  {exercise.elapsed:.0f}s  ·  {status}")
        else:
            self.run_button.configure(text="Hold" if self.panel.motion.running else "Run")
            self.run_button.state(["!disabled"])
            self.progress.configure(text="Manual aircraft control")
