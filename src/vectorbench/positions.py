"""Portable positions for the unified simulator and synthetic final presets."""

from dataclasses import fields
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .aircraft import Aircraft
from .navigation import runways
from .taxi import GroundAircraft
from .unified import UnifiedFlight


DISTANCES = (3, 5, 10, 15)
POSITION_FILES = (("VectorBench position", "*.json"),)
STATE_FIELDS = {field.name: type(field.default) for field in fields(Aircraft)}


def aircraft_state(aircraft):
    # GroundAircraft also contains the whole airport layout, which stays local.
    return {name: getattr(aircraft, name) for name in STATE_FIELDS}


def save_position(path, model):
    path = Path(path)
    model.aircraft.validate()
    data = {"position_version": 1, "aircraft": aircraft_state(model.aircraft),
            "parking_brake_override": model.parking_brake_override}
    payload = json.dumps(data, indent=2, allow_nan=False)
    temp = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
    try:
        with temp:
            temp.write(payload)
        Path(temp.name).replace(path)
    except OSError:
        Path(temp.name).unlink(missing_ok=True)
        raise


def _prepare_model(layout, state, limits, brake_override):
    """Validate and build a replacement before switching the live view."""
    aircraft = GroundAircraft(layout=layout, **state)
    aircraft.validate()
    if aircraft.altitude == aircraft.field_elevation and aircraft.climb_rate:
        raise ValueError("Ground positions require zero vertical speed.")
    model = UnifiedFlight(layout, limits)
    model.aircraft.apply(aircraft)
    model.parking_brake_override = brake_override
    model.sync_taxi()
    model.taxi.trail.clear()
    model.taxi.trail.append((model.taxi.x, model.taxi.y))
    model.update_mode()
    if model.mode == "Flight":
        model.guidance = model.new_guidance(model.aircraft)
        model.sync_targets()
    else:
        if model.mode == "Runway":
            model.heading = aircraft.heading
            model.speed = min(aircraft.speed, model.max_speed)
    model.history.reset(model.aircraft)
    return model


def load_position(path, layouts, limits):
    path = Path(path)
    if path.stat().st_size > 64 * 1024:
        raise ValueError("Position file exceeds 64 KB.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or type(data.get("position_version")) is not int or data["position_version"] != 1:
            raise ValueError("Choose a VectorBench position file (version 1).")
        state = data.get("aircraft")
        if not isinstance(state, dict) or state.keys() != STATE_FIELDS.keys():
            raise ValueError("Incomplete or unknown aircraft fields.")
        for name, expected in STATE_FIELDS.items():
            allowed = (int, float) if expected is float else (expected,)
            if type(state[name]) not in allowed:
                raise ValueError(f"Invalid {name.replace('_', ' ')}.")
        override = data.get("parking_brake_override")
        if override is not None and type(override) is not bool:
            raise ValueError("Invalid parking brake setting.")
        code = state["icao"]
        if code not in layouts:
            raise ValueError(f"Select {code} to download its airport layout before loading this position.")
        return _prepare_model(layouts[code], state, limits, override)
    except (RecursionError, OverflowError) as error:
        raise ValueError("Invalid position data.") from error


def approach_position(model, layout, label, distance):
    approach = runways(layout).get(label)
    if not approach or distance not in DISTANCES:
        raise ValueError("Choose a valid runway and final distance.")
    latitude, longitude, altitude = approach.position(distance)
    # Leave room to arm APP in level flight and capture the beam from below.
    state = aircraft_state(model.aircraft)
    state.update(icao=layout.icao, latitude=latitude, longitude=longitude,
                 field_elevation=layout.elevation, altitude=altitude - 100,
                 heading=approach.course, speed=110, climb_rate=0, flaps=2,
                 gear_down=True, engine_running=True, parking_brake=False)
    return _prepare_model(layout, state, model.limits(), None)


class PositionControls(ttk.Frame):
    def __init__(self, parent, view):
        super().__init__(parent)
        self.view = view
        for text, command in (("Save position", self.save), ("Load position", self.load)):
            ttk.Button(self, text=text, width=0, command=command).pack(side="left", expand=True, fill="x")
        self.menu = tk.Menu(self, tearoff=False, postcommand=self.populate)
        ttk.Menubutton(self, text="Final", menu=self.menu).pack(side="left", expand=True, fill="x")

    def populate(self):
        self.menu.delete(0, "end")
        for child in self.menu.winfo_children():
            child.destroy()
        layout = self.view.destination or self.view.model.taxi.layout
        if self.view.pending:
            self.menu.add_command(label="Waiting for airport layout…", state="disabled")
            return
        for label in runways(layout):
            distances = tk.Menu(self.menu, tearoff=False)
            self.menu.add_cascade(label=f"{layout.icao} RWY {label}", menu=distances)
            for distance in DISTANCES:
                distances.add_command(label=f"{distance} NM", command=lambda r=label, d=distance: self.place(layout, r, d))
        if self.menu.index("end") is None:
            self.menu.add_command(label="No usable runways", state="disabled")

    def save(self):
        view = self.view
        view.tick()
        try:
            path = filedialog.asksaveasfilename(parent=self, title="Save position",
                                                defaultextension=".json", filetypes=POSITION_FILES)
            if path:
                save_position(path, view.model)
        except (OSError, ValueError) as error:
            messagebox.showerror("Save position", str(error), parent=self)
        finally:
            view.previous = view.clock()

    def load(self):
        view = self.view
        view.tick()
        try:
            if view.pending:
                raise ValueError("Wait for the airport download to complete.")
            path = filedialog.askopenfilename(parent=self, title="Load position", filetypes=POSITION_FILES)
            if path:
                model = load_position(path, view.layouts, view.model.limits())
                view.install_model(model, held=True)
                view.tabs.select(0)
        except (OSError, ValueError) as error:
            messagebox.showerror("Load position", str(error), parent=self)
        finally:
            view.previous = view.clock()

    def place(self, layout, label, distance):
        view = self.view
        view.tick()
        try:
            model = approach_position(view.model, layout, label, distance)
            view.install_model(model, held=True)
            view.navcontrols.runway.set(label)
            view.tabs.select(0)
        except ValueError as error:
            messagebox.showerror("Final approach", str(error), parent=self)
        finally:
            view.previous = view.clock()
