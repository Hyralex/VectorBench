"""Interactive altitude versus cumulative ground distance on the unified desktop."""

from bisect import bisect_left, bisect_right
from dataclasses import replace
import math
import tkinter as tk
from tkinter import ttk

from .navigation import vector


def elapsed_label(seconds):
    hours, remainder = divmod(max(0, int(seconds)), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def clip_samples(points, start, end):
    """Interpolate crossings of the visible interval without joining segments."""
    result = []
    for index, point in enumerate(points):
        if index:
            previous = points[index-1]
            if previous.segment == point.segment and point.distance_nm > previous.distance_nm:
                for boundary in (start, end):
                    if previous.distance_nm < boundary < point.distance_nm:
                        fraction = (boundary-previous.distance_nm)/(point.distance_nm-previous.distance_nm)
                        result.append(replace(previous, distance_nm=boundary,
                                              altitude=previous.altitude+fraction*(point.altitude-previous.altitude)))
        if start <= point.distance_nm <= end:
            result.append(point)
    return result


class AltitudeProfile(ttk.Frame):
    def __init__(self, parent, view):
        super().__init__(parent)
        self.view = view
        self.window = None
        self.following = True
        self.drag = None
        self.selected = None
        self.bounds = None
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x")
        self.expanded = True
        self.toggle_button = ttk.Button(toolbar, text="▾ Altitude · ft MSL", command=self.toggle)
        self.toggle_button.pack(side="left", padx=4)
        ttk.Button(toolbar, text="Clear trail", command=view.clear_trail).pack(side="right", padx=2)
        ttk.Button(toolbar, text="Fit", width=5, command=self.fit).pack(side="right", padx=2)
        ttk.Button(toolbar, text="Live", width=5, command=self.follow).pack(side="right")
        self.readout = ttk.Label(self, text="", anchor="w")
        self.readout.pack(side="bottom", fill="x", padx=5)
        self.canvas = tk.Canvas(self, height=155, bg="#152a38", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", self.zoom)
        self.canvas.bind("<Button-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.pan)
        self.canvas.bind("<ButtonRelease-1>", self.end_drag)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Leave>", self.leave)

    def toggle(self):
        self.expanded = not self.expanded
        self.toggle_button.configure(text=("▾" if self.expanded else "▸")+" Altitude · ft MSL")
        if self.expanded:
            self.readout.pack(side="bottom", fill="x", padx=5)
            self.canvas.pack(fill="both", expand=True)
            self.after_idle(self.render)
        else:
            self.drag = None
            self.leave()
            self.canvas.pack_forget()
            self.readout.pack_forget()

    def fit(self):
        self.window = None
        self.follow()

    def follow(self):
        self.following = True
        self.selected = None
        self.view.map.inspected = None
        self.render()

    def distance_bounds(self, history):
        end = max(.1, history.distance_nm)
        if self.window is None:
            return 0., end
        start, span = self.window
        if self.following:
            start = history.distance_nm-span
        start = max(0., min(start, end-span))
        return start, start+span

    def zoom(self, event):
        if self.bounds is None:
            return
        left, right, start, end = self.bounds
        fraction = max(0., min(1., (event.x-left)/(right-left)))
        span = max(.02, min(max(.1, self.view.model.history.distance_nm),
                           (end-start)*(0.65 if event.delta > 0 else 1.5)))
        self.window = start + fraction*(end-start-span), span
        self.following = False
        self.render()
        return "break"

    def start_drag(self, event):
        if self.bounds:
            self.drag = event.x, self.bounds

    def pan(self, event):
        if self.drag:
            x, (left, right, start, end) = self.drag
            self.window = start+(x-event.x)/(right-left)*(end-start), end-start
            self.following = False
            self.selected = None
            self.view.map.inspected = None
            self.render()

    def end_drag(self, event):
        self.drag = None
        self.hover(event)

    def hover(self, event):
        if self.bounds is None or self.drag:
            return
        left, right, start, end = self.bounds
        if not left <= event.x <= right:
            self.leave()
            return
        distance_nm = start+(event.x-left)/(right-left)*(end-start)
        points = self.view.model.history.points()
        i = bisect_right(points, distance_nm, key=lambda p: p.distance_nm)
        self.selected = min(points[max(0,i-1):i+1], key=lambda p: abs(p.distance_nm-distance_nm))
        self.view.map.inspected = self.selected
        self.render()

    def leave(self, event=None):
        self.selected = None
        self.view.map.inspected = None
        self.render()

    def render(self):
        if not self.expanded:
            return
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 100 or h < 65:
            return
        model = self.view.model
        history = model.history
        left, right, top, bottom = 53, w-12, 20, h-23
        start, end = self.distance_bounds(history)
        self.bounds = left, right, start, end
        points = history.points()
        first = max(0, bisect_left(points, start, key=lambda p:p.distance_nm)-1)
        last = min(len(points), bisect_right(points, end, key=lambda p:p.distance_nm)+1)
        visible = clip_samples(points[first:last], start, end)
        planned = []
        route = self.view.route
        if route.plan and route.visible.get() and history.takeoff_nm is not None:
            offset = history.takeoff_nm
            for a, b in zip(route.plan.points, route.plan.points[1:]):
                if not (a.valid and b.valid) or offset >= end:
                    break
                length = vector((a.latitude, a.longitude), (b.latitude, b.longitude))[1]
                origin = offset
                offset += length
                if not length or offset <= start or None in (a.altitude, b.altitude):
                    continue
                slope = (b.altitude-a.altitude)/length
                planned.append([(d, a.altitude+(d-origin)*slope)
                                for d in (max(origin, start), min(offset, end))])
        references = [(history.origin_elevation, "Departure", "#8298a4")]
        glide = []
        approach = model.nav.approach
        if approach:
            distance, _, _ = approach.deviation(model.aircraft)
            threshold = history.distance_nm + distance
            entry = max(start, threshold-15)
            if entry < min(end, threshold):
                for d in (entry, min(end, threshold)):
                    glide.append((d, approach.position(threshold-d)[2]))
        if model.target_altitude is not None:
            references.append((model.target_altitude, "Selected", "#e2b862"))
        if self.view.destination is not None:
            references.append((self.view.destination.elevation, "Destination", "#8298a4"))
        elif model.aircraft.field_elevation != history.origin_elevation:
            references.append((model.aircraft.field_elevation, "Current field", "#8298a4"))
        altitudes = [p.altitude for p in visible] + [v for v, _, _ in references]
        altitudes.extend(alt for leg in planned for _, alt in leg)
        altitudes.extend(alt for _, alt in glide)
        lo, hi = min(altitudes), max(altitudes)
        step = next(v for power in range(1, 6) for v in (10**power, 2*10**power, 5*10**power)
                    if v >= max(100., (hi-lo)/3))
        lo = math.floor(lo/step)*step
        hi = max(lo+step*2, math.ceil(hi/step)*step)
        def x(distance_nm):
            return left+(distance_nm-start)/(end-start)*(right-left)
        def y(altitude):
            return bottom-(altitude-lo)/(hi-lo)*(bottom-top)
        c.delete("all")
        for altitude in range(int(lo), int(hi)+1, step):
            py = y(altitude)
            c.create_line(left, py, right, py, fill="#304a58")
            c.create_text(left-5, py, text=f"{altitude:,.0f}", anchor="e", fill="#b4cbd6")
        precision = 3 if end-start < .1 else 2 if end-start < 4 else 1 if end-start < 40 else 0
        for i in range(5):
            distance_nm = start+(end-start)*i/4
            px = x(distance_nm)
            c.create_line(px, top, px, bottom, fill="#304a58")
            c.create_text(px, bottom+10, text=f"{distance_nm:.{precision}f} NM", fill="#b4cbd6",
                          anchor="w" if i==0 else "e" if i==4 else "center")
        for leg in planned:
            c.create_line(*[(x(t), y(alt)) for t, alt in leg], fill="#ef99ff", width=2, dash=(6,4))
        if planned:
            c.create_text(left, 9, anchor="w", text="Plan · estimated", fill="#ef99ff")
        if glide:
            c.create_line(*[(x(t), y(alt)) for t, alt in glide], fill="#64ffc4", dash=(4, 3), width=2)
            c.create_text(left+130, 9, anchor="w", text="GS · estimated", fill="#64ffc4")
        for altitude, label, color in references:
            py = y(altitude)
            c.create_line(left, py, right, py, fill=color, dash=(3, 4))
            c.create_text(right-3, py-5, text=f"{label} {altitude:,.0f}", anchor="se", fill=color)
        # Retain the minimum and maximum altitude in each horizontal pixel bin.
        run = []
        segment = None
        bin_x = None
        bucket = []
        def flush_bucket():
            if bucket:
                extremes = [bucket[0], min(bucket, key=lambda p:p.altitude),
                            max(bucket, key=lambda p:p.altitude), bucket[-1]]
                run.extend((max(left,min(right,x(p.distance_nm))), y(p.altitude))
                           for p in sorted(set(extremes), key=lambda p:p.seconds))
                bucket.clear()
        def flush_run():
            flush_bucket()
            if len(run)>1:
                c.create_line(*run, fill="#53d9e7", width=2, tags="altitude-trail")
            run.clear()
        for p in visible:
            px = int(x(p.distance_nm))
            if p.segment != segment:
                flush_run()
                segment = p.segment
                bin_x = None
            if px != bin_x:
                flush_bucket()
                bin_x = px
            bucket.append(p)
        flush_run()
        for sample, color in ((history.latest, "#ffb33e"), (self.selected, "white")):
            if sample and start <= sample.distance_nm <= end and lo <= sample.altitude <= hi:
                px, py = x(sample.distance_nm), y(sample.altitude)
                c.create_oval(px-4, py-4, px+4, py+4, fill=color, outline="#152a38", tags="profile-marker")
        if history.latest.distance_nm > end:
            c.create_text(right-4, top+3, text="LIVE →", anchor="ne", fill="#ffb33e", tags="profile-live-offscreen")
        sample = history.latest
        text = f"Live {sample.distance_nm:.2f} NM · {sample.altitude:,.0f} ft"
        if self.selected:
            sample = self.selected
            text = (f"{sample.distance_nm:.2f} NM · {sample.altitude:,.0f} ft · "
                    f"{sample.latitude:.4f}, {sample.longitude:.4f} | {text}")
        self.readout.configure(text=text)
