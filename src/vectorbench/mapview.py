"""North-up moving map. Only visible tiles are requested, off the Tk thread."""

import math
import os
import time
import tkinter as tk
from tkinter import ttk
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .navigation import vector

CACHE = Path(os.getenv("LOCALAPPDATA", Path.home())) / "VectorBench" / "tiles"
MAX_LAT = 85.05112878


def bearing(aircraft, lat, lon):
    return vector((aircraft.latitude, aircraft.longitude), (lat, lon))[0]


def pixels(lat, lon, size):
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    y = math.asinh(math.tan(math.radians(lat)))
    return (lon + 180) / 360 * size, (1 - y / math.pi) / 2 * size


def coordinates(x, y, size):
    fraction = max(0, min(1, y / size))
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * fraction))))
    return lat, (x / size * 360) % 360 - 180


def fetch_tile(key):
    zoom, x, y = key
    path = CACHE / str(zoom) / str(x) / f"{y}.png"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return path.read_bytes()
    request = urllib.request.Request(
        f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png",
        headers={"User-Agent": "VectorBench/0.10.0rc3 (+https://github.com/Hyralex/VectorBench)"})
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            data = response.read(1048576)
    except OSError:
        if path.exists():
            return path.read_bytes()
        raise
    if not data.startswith(b"\x89PNG"):
        raise ValueError("Invalid map tile")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(f".{os.getpid()}.tmp")
        temp.write_bytes(data)
        temp.replace(path)
    except OSError:
        pass
    return data


class MovingMap:
    def __init__(self, canvas, place, fly=None):
        self.fly = fly
        self.canvas = canvas
        self.place = place
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.images = {}
        self.pending = {}
        self.zoom = 11
        self.online = True
        self.retry = 0
        self.view = None
        self.track = []
        self.last_track = 0
        self.history = None
        self.inspected = None
        self._trail_cache = None
        self.ruler = None
        self.measuring = False
        self.center = None
        self.drag = None
        self.menu = ttk.Frame(canvas, padding=6)
        self.location = ttk.Label(self.menu, padding=5)
        self.location.pack()
        self.move = ttk.Button(self.menu, text="Move aircraft here", style="Accent.TButton")
        self.move.pack(fill="x")
        self.measure_button = ttk.Button(self.menu, text="Measure from here")
        self.fit_button = ttk.Button(self.menu, text="Fit flight trail", command=self.fit_history)
        if not fly:
            self.measure_button.pack(fill="x", pady=(4, 0))
            self.fit_button.pack(fill="x", pady=(4, 0))
            canvas.bind("<Motion>", self.move_ruler)
            canvas.winfo_toplevel().bind("<Escape>", lambda e: self.clear_ruler(), add="+")
        self.vector = ttk.Button(self.menu, text="Fly heading toward here")
        if fly:
            self.vector.pack(fill="x", pady=(5, 0))
        canvas.bind("<MouseWheel>", lambda e: self.scale(1 if e.delta > 0 else -1, e))
        canvas.bind("<Button-1>", self.begin_drag)
        canvas.bind("<B1-Motion>", self.pan)
        canvas.bind("<ButtonRelease-1>", self.end_drag)
        canvas.winfo_toplevel().bind("<Escape>", lambda e: self.menu.place_forget(), add="+")
        canvas.winfo_toplevel().bind("<ButtonPress-1>", self.dismiss, add="+")
        canvas.bind("<Button-3>", self.pick)
        canvas.tag_bind("credit", "<Button-1>", lambda e: webbrowser.open("https://www.openstreetmap.org/copyright"))

    def dismiss(self, event):
        if event.widget not in (self.move, self.vector, self.measure_button, self.fit_button):
            self.menu.place_forget()

    def fit_history(self):
        self.fit((p.latitude, p.longitude) for p in self.history.points())

    def fit(self, points):
        projected = [pixels(lat, lon, 1) for lat, lon in points]
        if not projected:
            return
        # Centre the smallest longitude interval even on flights across 180°.
        xs = sorted(x for x, _ in projected)
        gaps = [(b-a, b) for a, b in zip(xs, xs[1:]+[xs[0]+1])]
        gap, start = max(gaps)
        north = min(y for _, y in projected)
        south = max(y for _, y in projected)
        self.center = coordinates(start+(1-gap)/2, (north+south)/2, 1)
        width = max(1, self.canvas.winfo_width()-90)
        height = max(1, self.canvas.winfo_height()-80)
        scale = min(width/max(1-gap, 1e-10), height/max(south-north, 1e-10))
        self.zoom = max(0, min(19, math.floor(math.log2(scale/256))))
        self.end_drag()
        self.menu.place_forget()

    def start_ruler(self, point):
        self.menu.place_forget()
        self.ruler = point, point
        self.measuring = True
        self.canvas.configure(cursor="crosshair")

    def clear_ruler(self):
        self.menu.place_forget()
        self.ruler = None
        self.measuring = False
        self.canvas.configure(cursor="")

    def move_ruler(self, event):
        if self.measuring and self.view:
            left, top, size = self.view
            self.ruler = self.ruler[0], coordinates(left+event.x, top+event.y, size)

    def follow(self):
        self.menu.place_forget()
        self.center = None
        self.end_drag()

    def begin_drag(self, event):
        if self.measuring:
            self.move_ruler(event)
            self.measuring = False
            return "break"
        if self.view and "credit" not in self.canvas.gettags("current"):
            self.drag = event.x, event.y, self.view
            self.canvas.configure(cursor="fleur")

    def end_drag(self, event=None):
        self.drag = None
        self.canvas.configure(cursor="")

    def pan(self, event):
        if self.drag:
            x, y, (left, top, size) = self.drag
            self.center = coordinates(left + self.canvas.winfo_width()/2 + x - event.x,
                                      top + self.canvas.winfo_height()/2 + y - event.y, size)

    def scale(self, step, event=None):
        zoom = max(0, min(19, self.zoom + step))
        if not self.view or zoom == self.zoom:
            return
        self.menu.place_forget()
        self.end_drag()
        if event:
            left, top, size = self.view
            factor = (256 << zoom) / size
            cx = (left + event.x) * factor + self.canvas.winfo_width()/2 - event.x
            cy = (top + event.y) * factor + self.canvas.winfo_height()/2 - event.y
            self.center = coordinates(cx, cy, 256 << zoom)
        self.zoom = zoom

    def pick(self, event):
        if not self.view:
            return
        left, top, size = self.view
        if not 0 <= top + event.y <= size:
            return
        lat, lon = coordinates(left + event.x, top + event.y, size)
        self.location.configure(text=f"{lat:.5f}°, {lon:.5f}°")
        self.move.configure(command=lambda: self.place(lat, lon))
        if self.ruler:
            self.measure_button.configure(text="Clear measurement", command=self.clear_ruler)
        else:
            self.measure_button.configure(text="Measure from here", command=lambda: self.start_ruler((lat, lon)))
        def vector():
            self.menu.place_forget()
            self.fly(lat, lon)
        self.vector.configure(command=vector)
        self.menu.update_idletasks()
        x = min(event.x, self.canvas.winfo_width() - self.menu.winfo_reqwidth())
        y = min(event.y, self.canvas.winfo_height() - self.menu.winfo_reqheight())
        self.menu.place(x=max(0, x), y=max(0, y))
        self.move.focus_set()

    def tiles(self, left, top, w, h, now):
        count = 1 << self.zoom
        visible = {}
        for x in range(math.floor(left / 256), math.ceil((left + w) / 256)):
            for y in range(max(0, math.floor(top / 256)), min(count, math.ceil((top + h) / 256))):
                visible.setdefault((self.zoom, x % count, y), []).append((x * 256 - left, y * 256 - top))
        for key, task in list(self.pending.items()):
            if key not in visible and task.cancel():
                del self.pending[key]
            elif task.done():
                del self.pending[key]
                try:
                    self.images[key] = tk.PhotoImage(master=self.canvas, data=task.result())
                except (OSError, ValueError, tk.TclError):
                    self.retry = now + 30
        if len(self.images) > 80:
            self.images = {k: v for k, v in self.images.items() if k in visible}
        missing = False
        for key, positions in visible.items():
            if key in self.images:
                for point in positions:
                    self.canvas.create_image(*point, image=self.images[key], anchor="nw")
            else:
                missing = True
                if key not in self.pending and now >= self.retry:
                    self.pending[key] = self.pool.submit(fetch_tile, key)
        return missing

    def draw(self, a, guidance=None, traffic=None, overlay=None):
        c = self.canvas
        now = time.monotonic()
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 10:
            return
        c.delete("all")
        x, y = w / 2, h / 2
        size = 256 << self.zoom
        cx, cy = pixels(*(self.center or (a.latitude, a.longitude)), size)
        mapped = self.online and abs(a.latitude) <= MAX_LAT
        self.view = (cx-x, cy-y, size) if mapped else None
        message = ""
        if mapped:
            if self.tiles(cx-x, cy-y, w, h, now):
                message = "Map unavailable · retrying" if now < self.retry else "Loading map…"
            c.create_rectangle(w-188, h-23, w, h, fill="#112333", outline="")
            c.create_text(w-7, h-12, text="© OpenStreetMap contributors", anchor="e",
                          fill="white", font=("Segoe UI", 9), tags="credit")
        else:
            if self.online:
                message = "Outside map coverage"
            for radius in (2, 4, 6):
                r = radius * min(w, h) / 13
                c.create_oval(x-r, y-r, x+r, y+r, outline="#37566b")
                c.create_text(x+6, y-r, text=f"{radius} NM", anchor="w", fill="#adc8da")
        if message:
            c.create_rectangle(0, 0, 210, 28, fill="#112333", outline="")
            c.create_text(10, 14, text=message, anchor="w", fill="white")
        if self.history is None and now - self.last_track >= 0.5:
            point = a.latitude, a.longitude
            if not self.track or self.track[-1] != point:
                self.track.append(point)
                self.track = self.track[-600:]
            self.last_track = now
        def project(lat, lon):
            if mapped:
                tx, ty = pixels(lat, lon, size)
                return x + (tx-cx+size/2) % size - size/2, y + ty-cy
            scale = min(w, h) / 13 * 60
            return (x + ((lon-a.longitude+180) % 360-180)*scale*math.cos(math.radians(a.latitude)),
                    y - (lat-a.latitude)*scale)

        if overlay and mapped:
            overlay(project, size)
        if self.history is not None:
            key = (self.history, self.history.generation, self.zoom)
            if self._trail_cache is None or self._trail_cache[0] != key:
                self._trail_cache = (key, [], 0, None)
            _, segments, count, previous = self._trail_cache
            if count < len(self.history.samples):
                for sample in self.history.samples[count:]:
                    if previous is None or sample.segment != previous.segment:
                        if previous is not None:
                            segments[-1].append(previous)
                        segments.append([sample])
                    elif math.dist(pixels(sample.latitude, sample.longitude, size),
                                   pixels(segments[-1][-1].latitude, segments[-1][-1].longitude, size)) >= 1.5:
                        segments[-1].append(sample)
                    previous = sample
                self._trail_cache = key, segments, len(self.history.samples), previous
            for segment in segments:
                points = [project(p.latitude, p.longitude) for p in segment]
                if segment is segments[-1]:
                    points.append(project(previous.latitude, previous.longitude))
                    points.append(project(a.latitude, a.longitude))
                # Split at the map's wrap seam, avoiding a line across the globe.
                run = []
                for point in points:
                    if run and mapped and abs(point[0]-run[-1][0]) > size/2:
                        if len(run) > 1:
                            c.create_line(*run, fill="#53d9e7", width=2, tags="flight-trail")
                        run = []
                    run.append(point)
                    if len(run) == 512:
                        c.create_line(*run, fill="#53d9e7", width=2, tags="flight-trail")
                        run = [point]
                if len(run) > 1:
                    c.create_line(*run, fill="#53d9e7", width=2, tags="flight-trail")
            if self.inspected is not None:
                tx, ty = project(self.inspected.latitude, self.inspected.longitude)
                c.create_oval(tx-6, ty-6, tx+6, ty+6, outline="#ffffff", width=2, tags="history-marker")
        else:
            points = [project(*p) for p in self.track[-90:]] + [project(a.latitude, a.longitude)]
            for offset, color in enumerate(("#315973", "#3685a0", "#53c6df", "#6af0ff")):
                segment = points[offset*len(points)//4:(offset+1)*len(points)//4+1]
                if len(segment) > 1:
                    c.create_line(*segment, fill=color, width=2)
        if self.ruler and mapped:
            origin, target = self.ruler
            course, distance = vector(origin, target)
            x1, y1 = project(*origin)
            x2, y2 = project(*target)
            x2 = x1 + (x2-x1+size/2) % size - size/2
            c.create_line(x1, y1, x2, y2, width=2, fill="#ffe06b", dash=(5, 3))
            c.create_rectangle(6, h-32, 216, h-5, fill="#112333", outline="")
            c.create_text(14, h-19, anchor="w", fill="white",
                          text=f"{distance:.2f} NM   {course:05.1f}°T   Esc to clear")
        if traffic:
            tx, ty = project(traffic.latitude, traffic.longitude)
            c.create_polygon(tx, ty-6, tx+6, ty, tx, ty+6, tx-6, ty, fill="#ff8eb6", outline="#121722")
            c.create_text(tx+10, ty, text=f"{traffic.callsign}  {traffic.altitude:.0f} ft", anchor="w",
                          fill="#ff8eb6", font=("Segoe UI", 10, "bold"))
        x, y = project(a.latitude, a.longitude)
        if guidance:
            angle = math.radians(guidance.heading)
            c.create_line(x, y, x+180*math.sin(angle), y-180*math.cos(angle),
                          dash=(6, 5), fill="#60f2ff", width=2, arrow="last")
        angle = math.radians(a.heading)
        sin, cos = math.sin(angle), math.cos(angle)
        plane = []
        for u, v in [(0,-22),(3,-17),(3,-6),(20,3),(20,7),(3,4),(2,14),(8,18),
                     (8,21),(0,19),(-8,21),(-8,18),(-2,14),(-3,4),(-20,7),(-20,3),(-3,-6),(-3,-17)]:
            plane.extend((x+u*cos-v*sin, y+u*sin+v*cos))
        c.create_polygon(*plane, fill="#ffb33e", outline="#102235", width=2)
