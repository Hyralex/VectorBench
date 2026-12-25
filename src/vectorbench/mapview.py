"""North-up moving map. Only visible tiles are requested, off the Tk thread."""

import math
import os
import time
import tkinter as tk
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CACHE = Path(os.getenv("LOCALAPPDATA", Path.home())) / "VectorBench" / "tiles"
MAX_LAT = 85.05112878


def pixels(lat, lon, size):
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    y = math.asinh(math.tan(math.radians(lat)))
    return (lon + 180) / 360 * size, (1 - y / math.pi) / 2 * size


def fetch_tile(key):
    zoom, x, y = key
    path = CACHE / str(zoom) / str(x) / f"{y}.png"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        return path.read_bytes()
    request = urllib.request.Request(
        f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png",
        headers={"User-Agent": "VectorBench/0.1.1 (+https://github.com/Hyralex/VectorBench)"})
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
    def __init__(self, canvas, place):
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
        canvas.bind("<MouseWheel>", lambda e: self.scale(1 if e.delta > 0 else -1))
        canvas.bind("<Button-3>", self.pick)
        canvas.tag_bind("credit", "<Button-1>", lambda e: webbrowser.open("https://www.openstreetmap.org/copyright"))

    def scale(self, step):
        self.zoom = max(3, min(17, self.zoom + step))

    def pick(self, event):
        if self.view:
            x, y, size = self.view
            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + event.y) / size))))
            self.place(lat, ((x + event.x) / size * 360) % 360 - 180)

    def tiles(self, left, top, w, h, now):
        count = 1 << self.zoom
        visible = {}
        for x in range(math.floor(left / 256), math.ceil((left + w) / 256)):
            for y in range(max(0, math.floor(top / 256)), min(count, math.ceil((top + h) / 256))):
                visible[self.zoom, x % count, y] = (x * 256 - left, y * 256 - top)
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
        for key, point in visible.items():
            if key in self.images:
                self.canvas.create_image(*point, image=self.images[key], anchor="nw")
            else:
                missing = True
                if key not in self.pending and now >= self.retry:
                    self.pending[key] = self.pool.submit(fetch_tile, key)
        return missing

    def draw(self, a):
        c = self.canvas
        now = time.monotonic()
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < 10:
            return
        c.delete("all")
        x, y = w / 2, h / 2
        size = 256 << self.zoom
        cx, cy = pixels(a.latitude, a.longitude, size)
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
        if now - self.last_track >= 0.5:
            point = a.latitude, a.longitude
            if not self.track or self.track[-1] != point:
                self.track.append(point)
                self.track = self.track[-600:]
            self.last_track = now
        points = []
        for lat, lon in self.track:
            if mapped:
                tx, ty = pixels(lat, lon, size)
                points.extend((x + (tx-cx+size/2) % size - size/2, y + ty-cy))
            else:
                scale = min(w, h) / 13 * 60
                points.extend((x + ((lon-a.longitude+180) % 360-180)*scale*math.cos(math.radians(a.latitude)),
                               y - (lat-a.latitude)*scale))
        if points:
            c.create_line(*points, x, y, fill="#086faf", width=4)
            c.create_line(*points, x, y, fill="#56ecff", width=2)
        angle = math.radians(a.heading)
        sin, cos = math.sin(angle), math.cos(angle)
        plane = []
        for u, v in [(0,-22),(3,-17),(3,-6),(20,3),(20,7),(3,4),(2,14),(8,18),
                     (8,21),(0,19),(-8,21),(-8,18),(-2,14),(-3,4),(-20,7),(-20,3),(-3,-6),(-3,-17)]:
            plane.extend((x+u*cos-v*sin, y+u*sin+v*cos))
        c.create_polygon(*plane, fill="#ffb33e", outline="#102235", width=2)
