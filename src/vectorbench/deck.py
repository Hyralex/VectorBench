"""Compact Tk flight instruments. The panel owns time and mode changes."""

import math
import tkinter as tk
from tkinter import ttk

from .guidance import CEILING, MAX_SPEED, MAX_VS, MIN_SPEED, heading_error
from .taxi import MAX_TAXI_SPEED

CYAN = "#5de5e8"
AMBER = "#ffcb74"
WHITE = "#f3faff"
MUTED = "#9ebaca"
DARK = "#0a1722"
EDGE = "#284357"
BG = "#102231"
FACE = ("Consolas", -16, "bold")
LABEL = ("Segoe UI", -12, "bold")
SMALL = ("Consolas", -12)


def _text(canvas, x, y, text, color=WHITE, font=FACE, **kw):
    canvas.create_text(x, y, text=text, fill=color, font=font, **kw)


def _value(name, value):
    if value is None:
        return "—"
    if name == "heading":
        return f"{round(value) % 360:03}°"
    if name == "climb_rate":
        return f"{value:+.0f}"
    return f"{value:,.0f}"


def _next(value, delta):
    """Advance to the next detent in the requested direction."""
    return (math.floor(value / delta) + 1) * delta


class Selector(tk.Canvas):
    def __init__(self, parent, deck, name, title):
        self.slider = name in ("speed", "climb_rate")
        super().__init__(parent, width=83 if self.slider else 128, height=180 if self.slider else 88,
                         bg=BG, takefocus=True, highlightthickness=1,
                         highlightbackground=EDGE, highlightcolor=CYAN)
        self.deck = deck
        self.name = name
        self.title = title
        self.step = 100 if name in ("climb_rate", "altitude") else 1
        self.bounds = (MIN_SPEED, MAX_SPEED) if name == "speed" else (-MAX_VS, MAX_VS)
        self.start_y = None
        self.preview = None
        self.editor = None
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Double-Button-1>", self.double)
        self.bind("<Return>", self.edit)
        self.bind("<Escape>", lambda _: self.cancel())
        for key, direction in (("Up", 1), ("Right", 1), ("Down", -1), ("Left", -1)):
            self.bind("<" + key + ">", lambda e, d=direction: self.nudge(d, e.state))
        if name == "altitude":
            self.bind("<Button-3>", self.toggle_step)
            self.bind("<space>", self.toggle_step)

    @property
    def selected(self):
        if self.preview is not None:
            return self.preview
        g = self.deck.panel.guidance
        if g:
            return getattr(g,self.name)
        if self.deck.unified and self.name=="heading":
            return self.deck.panel.aircraft.heading
        return None

    def cancel(self):
        self.preview = self.start_y = None
        if self.editor is not None:
            self.deck.error = ""
            self.editor.destroy()
            self.editor = None

    def toggle_step(self, event):
        self.focus_set()
        self.step = 1000 if self.step == 100 else 100
        self.draw()
        return "break"

    def command(self, value):
        self.deck.perform(self.deck.panel.select, self.name, value)

    def nudge(self, ticks, state):
        if not self.deck.panel.guidance:
            return None if self.deck.unified else "break"
        value = self.selected
        if value is None:
            value = self.deck.panel.aircraft.altitude
        step = 10 if self.name == "heading" and state & 1 else self.step
        direction = step if ticks > 0 else -step
        if self.name == "altitude":
            value = _next(value, direction) + (abs(ticks) - 1) * direction
        else:
            value += ticks * step
        if self.name == "heading":
            value %= 360
        else:
            lo, hi = (self.bounds if self.slider else
                      (self.deck.panel.aircraft.field_elevation, CEILING))
            value = max(lo, min(hi, value))
        self.command(value)
        return "break"

    def double(self, event):
        if event.y < 49:
            self.edit(event)
        else:
            self.press(event)

    def edit(self, event):
        if self.editor is not None or not self.deck.panel.guidance:
            return
        self.start_y = self.preview = None
        self.deck.error = ""
        entry = self.editor = ttk.Entry(self, justify="center", font=FACE)
        entry.place(x=2, y=18, relwidth=1, width=-4, height=30)
        value = self.selected
        if value is not None:
            entry.insert(0, str(round(value, 6)))
            entry.select_range(0, "end")
        entry.bind("<Escape>", lambda _: self.focus_set())
        entry.bind("<FocusOut>", lambda _: self.cancel())
        entry.bind("<Return>", self.commit)
        entry.focus_set()

    def commit(self, event):
        try:
            number = float(self.editor.get().strip())
        except ValueError:
            self.deck.error = "Enter a number, or press Escape to cancel."
            return "break"
        if self.deck.perform(self.deck.panel.select, self.name, number):
            self.focus_set()
        return "break"

    def press(self, event):
        self.focus_set()
        if self.name == "altitude" and event.y >= 46 and event.x > self.winfo_width() / 2:
            self.toggle_step(event)
        elif self.deck.panel.guidance and event.y >= 46:
            self.start_y = event.y
            self.drag(event)

    def drag(self, event):
        if self.start_y is None or not self.deck.panel.guidance:
            return
        if self.slider:
            lo, hi = self.bounds
            fraction = (event.y - 58) / max(1, self.winfo_height() - 162)
            step = 5 if self.name == "speed" else self.step
            value = min(hi, max(lo, round((hi - fraction * (hi - lo)) / step) * step))
            if self.name == "climb_rate":
                self.preview = value
            elif value != self.selected:
                self.command(value)
        else:
            ticks = int((self.start_y - event.y) / 4)
            if ticks:
                self.start_y -= ticks * 4
                self.nudge(ticks, event.state)

    def release(self, event):
        if self.preview is not None and self.deck.panel.guidance:
            self.command(self.preview)
        self.preview = self.start_y = None

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        x = w / 2
        selected = self.selected
        actual = getattr(self.deck.panel.aircraft, self.name)
        title = self.title
        if self.deck.unified and self.deck.panel.control_mode=="Ground":
            title = {"heading":"HDG · ACT","speed":"GS · ACT"}.get(self.name,title)
        _text(self, x, 12, title, MUTED, LABEL)
        self.create_rectangle(5, 23, w-5, 46, fill=DARK, outline=EDGE)
        _text(self, x, 34, _value(self.name, selected), CYAN)
        if self.slider:
            top, bottom = 58, h - 104
            lo, hi = self.bounds

            def y(value):
                return top + (hi - min(hi, max(lo, value))) / (hi - lo) * (bottom - top)

            self.create_line(x + 10, top, x + 10, bottom, width=3, fill=EDGE)
            if self.name=="speed":
                interval=10 if hi<=30 else 50 if hi<=300 else 100
                ticks=sorted({lo,hi,*range(interval,int(hi),interval)})
            else:
                ticks=range(-3000,3001,1000)
            for v in ticks:
                self.create_line(x+3, y(v), x+16, y(v), fill=MUTED)
                _text(self, x, y(v), str(v), MUTED, SMALL, anchor="e")
            if selected is not None:
                sy = y(selected)
                self.create_rectangle(x+1, sy-4, x+19, sy+4, fill=CYAN, outline=DARK)
            ay = y(actual)
            self.create_polygon(x+12, ay, x+26, ay+6, x+26, ay-6, fill=WHITE, outline=DARK)
            _text(self, x, h-78, "ACT", MUTED, LABEL)
            _text(self, x, h-58, _value(self.name, actual))
            _text(self, x, h-29, "kt" if self.name == "speed" else "ft/min", MUTED, LABEL)
        else:
            cx, cy = w*.26, (h+46)/2
            self.create_oval(cx-18, cy-18, cx+18, cy+18, fill=DARK, outline=EDGE, width=3)
            self.create_line(cx, cy-15, cx, cy-7, fill=CYAN, width=3)
            if self.name == "altitude":
                self.create_rectangle(x, cy-12, w-5, cy+12, fill=EDGE, outline="")
            _text(self, w*.73, cy, f"{self.step} ft" if self.name == "altitude" else "1° / 10°",
                  CYAN if self.name == "altitude" else MUTED, SMALL)


class Deck(ttk.Frame):
    def __init__(self, parent, panel):
        super().__init__(parent, padding=5)
        self.panel = panel
        self.unified = getattr(panel, "unified_controls", False)
        self.error = ""
        self.last_guidance = None
        self.last_frame = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        actions = ttk.Frame(self)
        actions.grid(row=0, column=0, sticky="ew")
        self.direct = ttk.Button(actions, text="Direct", command=lambda: self.perform(panel.direct))
        if not self.unified:
            self.direct.pack(side="left")
        self.guide = ttk.Button(actions, text="Guided", command=lambda: self.perform(panel.engage))
        if not self.unified:
            self.guide.pack(side="left", padx=4)
        self.level = ttk.Button(actions, text="Level", command=lambda: self.perform(panel.brake_or_level) if self.unified else self.perform(panel.select, "climb_rate", 0))
        self.level.pack(side="right")
        self.status = ttk.Label(self, font=LABEL, anchor="center")
        self.status.grid(row=1, column=0, sticky="ew", pady=5)
        board = ttk.Frame(self)
        board.grid(row=2, column=0, sticky="nsew")
        board.rowconfigure(0, weight=1)
        board.columnconfigure(1, weight=1)
        self.instruments = tk.Canvas(board, bg=DARK, width=170, height=225, highlightthickness=0)
        self.instruments.grid(row=0, column=1, sticky="nsew", padx=4)
        knobs = ttk.Frame(self)
        knobs.grid(row=3, column=0, sticky="ew", pady=4)
        knobs.columnconfigure((0, 1), weight=1)
        self.controls = {}
        for parent_frame, column, name, title in ((board, 0, "speed", "IAS · SEL"),
                                                  (board, 2, "climb_rate", "VS · SEL"),
                                                  (knobs, 0, "heading", "HDG · SEL"),
                                                  (knobs, 1, "altitude", "ALT · SEL")):
            control = self.controls[name] = Selector(parent_frame, self, name, title)
            control.grid(row=0, column=column, sticky="nsew", padx=1)
        self.hint = ttk.Label(self, anchor="center", justify="center", font=("Segoe UI", -12),
                              wraplength=350)
        self.hint.grid(row=4, column=0, sticky="ew")
        self.winfo_toplevel().bind("<MouseWheel>", self.wheel, add="+")

    def wheel(self, event):
        control = event.widget if event.widget in self.controls.values() else self.winfo_containing(event.x_root, event.y_root)
        if control in self.controls.values() and event.delta:
            ticks = int(event.delta / 120) or (1 if event.delta > 0 else -1)
            return control.nudge(ticks, event.state)

    def perform(self, action, *args):
        try:
            action(*args)
        except ValueError as exc:
            self.error = str(exc)
            return False
        self.error = ""
        return True

    def render(self):
        g = self.panel.guidance
        if g is not self.last_guidance:
            self.last_guidance = g
            for control in self.controls.values():
                control.cancel()
            self.error = ""
        if not self.winfo_ismapped():
            return
        a = self.panel.aircraft
        scripted = self.panel.exercise is not None
        control_mode = self.panel.control_mode if self.unified else None
        if self.unified:
            self.controls["speed"].bounds = (0,MAX_TAXI_SPEED) if control_mode=="Ground" else (0 if control_mode=="Runway" else MIN_SPEED,self.panel.model.max_speed)
        frame = (self.instruments.winfo_width(), self.instruments.winfo_height(), scripted, a.heading, a.altitude,
                 a.speed, a.climb_rate, g.snapshot() if g else None, self.error, control_mode, self.controls["speed"].bounds, getattr(g,"max_bank",None),
                 self.controls["climb_rate"].preview)
        if frame == self.last_frame:
            return
        self.last_frame = frame
        self.guide.state(["disabled" if g else "!disabled"])
        self.direct.state(["!disabled" if g or scripted else "disabled"])
        self.level.state(["!disabled" if g else "disabled"])
        self.guide.configure(style="Accent.TButton" if g else "TButton")
        self.direct.configure(style="Accent.TButton" if not g and not scripted else "TButton")
        if self.unified and control_mode == "Ground":
            mode = "GROUND"
            hint = "Taxi with arrow keys or W A D. Flight selections unlock on the runway."
        elif self.unified and control_mode == "Runway":
            mode = "RUNWAY · TAKEOFF"
            hint = "Select speed and positive VS to lift off at 110 kt."
        elif g:
            mode = f"{g.lateral}   ·   {g.vertical}"
            hint = "Drag or scroll to adjust. Double-click SEL for exact input.\nShift for 10° turns. Click the altitude step to change it."
        elif scripted:
            mode = "SCRIPTED"
            hint = "Choose Guided to take over an airborne exercise."
        else:
            mode = f"DIRECT   ·   Continues at {a.climb_rate:+.0f} ft/min"
            hint = "Choose Guided in flight to set targets.\nUse Setup for direct edits."
        if self.unified:
            self.level.configure(text="Stop" if control_mode == "Runway" else "Level")
        self.status.configure(text=mode, foreground=AMBER if g and g.altitude is None else CYAN)
        self.hint.configure(text=self.error or hint, foreground=AMBER if self.error else MUTED)
        for control in self.controls.values():
            control.draw()
        self.draw_instruments(a, g)

    def draw_instruments(self, a, g):
        c = self.instruments
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        x, y = w/2, (h-141)/2
        bank = g.bank if g else 0
        slope = math.tan(math.radians(bank)) * x
        c.create_rectangle(0, 0, w, 2*y, fill="#164967", outline="")
        c.create_polygon(0, y+slope, w, y-slope, w, 2*y, 0, 2*y, fill="#65442f")
        c.create_line(0, y+slope, w, y-slope, fill=WHITE, width=2)
        for sign in (-1, 1):
            c.create_line(x+sign*37, y, x+sign*11, y, x+sign*11, y+6, fill=AMBER, width=3)
        c.create_oval(x-3, y-3, x+3, y+3, fill=AMBER, outline="")
        bank_limit = max(25,getattr(g,"max_bank",25),abs(bank))
        pixels_per_degree = min(2., (x-12)/bank_limit)
        for fraction in (-1,-.6,0,.6,1):
            offset=fraction*bank_limit*pixels_per_degree
            c.create_line(x+offset,3,x+offset,10,fill=MUTED)
        bug = x+bank*pixels_per_degree
        c.create_polygon(bug, 10, bug-5, 17, bug+5, 17, fill=WHITE)
        _text(c, x, 2*y-12, f"BANK ONLY  {bank:+.0f}°", WHITE, SMALL)
        line = h-141
        c.create_rectangle(0, line, w, h, fill=DARK, outline="")
        for hdg in range(0, 360, 5):
            dx = heading_error(hdg, a.heading) * w/80
            if abs(dx) <= x:
                c.create_line(x+dx, line+4, x+dx, line+(9 if hdg % 10 else 13), fill=MUTED)
                if not hdg % 20:
                    _text(c, x+dx, line+21, f"{hdg:03}", MUTED, SMALL)
        if g or self.unified:
            dx = heading_error(g.heading if g else a.heading, a.heading) * w/80
            if abs(dx) > x-7:
                _text(c, w-9 if dx > 0 else 9, line+9, "▶" if dx > 0 else "◀", CYAN, LABEL)
            else:
                c.create_polygon(x+dx, line+12, x+dx-7, line+2, x+dx+7, line+2, fill=CYAN)
        c.create_line(x, line+25, x, line+31, fill=WHITE, width=2)
        _text(c, x, line+43, "ACT " + _value("heading", a.heading))
        c.create_line(12, line+60, w-12, line+60, fill=EDGE)
        _text(c, x, line+77, "SEL " + _value("altitude", g.altitude if g else None), CYAN)
        _text(c, x, line+103, _value("altitude", a.altitude), WHITE, ("Consolas", -27, "bold"))
        _text(c, x, line+127, "ACT · FT MSL", MUTED, LABEL)
