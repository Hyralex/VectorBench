"""North-up, aircraft-centred taxi chart. All layout coordinates are east/south metres."""

import math

GRASS = "#182f30"
ASPHALT = "#445361"
INK = "#0c1b25"
MINT = "#78f6d1"
GOLD = "#f3c866"
WHITE = "#eef7f8"

# Aircraft silhouette, nose towards north, in pixels at nominal scale.
PLANE = ((0, -19), (2, -17), (3, -13), (3, -6), (17, 1), (17, 5),
         (3, 2), (2, 11), (7, 14), (7, 16), (0, 15), (-7, 16), (-7, 14),
         (-2, 11), (-3, 2), (-17, 5), (-17, 1), (-3, -6), (-3, -13), (-2, -17))


def rotated(points, x, y, heading, scale=1):
    angle = math.radians(heading)
    sin, cos = math.sin(angle) * scale, math.cos(angle) * scale
    return [(x + a * cos - b * sin, y + a * sin + b * cos) for a, b in points]


class TaxiMap:
    """Keep scenery on the canvas and pan it in one Tk call between tile margins."""

    def __init__(self, canvas, reposition):
        self.canvas = canvas
        self.reposition = reposition
        self.zoom = 1.55
        self.layout = self.view = self.last = self.heading = None
        self.anchor = self.centre = (0, 0)
        canvas.configure(background=GRASS, highlightthickness=0)
        canvas.bind("<Button-1>", self.pick)
        canvas.bind("<MouseWheel>", self.wheel)
        canvas.bind("<Button-4>", lambda _: self.zoom_by(1.2))
        canvas.bind("<Button-5>", lambda _: self.zoom_by(1/1.2))

    def zoom_by(self, factor):
        self.zoom = max(.11, min(5., self.zoom * factor))

    def wheel(self, event):
        self.zoom_by(1.2 ** max(-8, min(8, event.delta / 120)))
        return "break"

    def pick(self, event):
        if self.view is not None:
            width, height, scale = self.view
            x, y = self.centre
            self.canvas.focus_set()
            self.reposition(x + (event.x - width / 2) / scale, y + (event.y - height / 2) / scale)

    def project(self, point):
        width, height, scale = self.view
        x, y = self.centre
        return width / 2 + (point[0] - x) * scale, height / 2 + (point[1] - y) * scale

    def draw(self, taxi):
        c = self.canvas
        view = c.winfo_width(), c.winfo_height(), self.zoom
        if min(view[:2]) < 10:
            return
        centre = taxi.x, taxi.y

        # Keep a buffer outside the viewport. Only resize, zoom, relocation and
        # long traversals need a fresh pass over the airport graph.
        rebuild = (view != self.view or taxi.layout is not self.layout
                   or math.dist(centre, self.anchor) * self.zoom > 128)
        previous = self.centre
        # Tk rasterises strokes on whole pixels. Keep the chart fixed for subpixel
        # motion so an overview does not repaint thousands of paths on every tick.
        if not rebuild:
            centre = tuple(p + round((v-p)*self.zoom) / self.zoom for p, v in zip(previous, centre))
        moved = centre != previous
        self.view, self.centre = view, centre
        if rebuild:
            self.anchor, self.layout = centre, taxi.layout
            self.scenery()
            self.compass()
        elif moved:
            c.move("taxi-world", (previous[0] - centre[0]) * self.zoom, (previous[1] - centre[1]) * self.zoom)

        # Compare small live inputs only. Never compare all edges on idle frames.
        state = taxi.challenge, taxi.goal, taxi.won, tuple(taxi.route), tuple(taxi.trail)
        if rebuild or moved or self.last != state:
            self.last = state
            c.delete("taxi-live")
            self.path(taxi)
            self.checkpoint(taxi)
        elif taxi.heading == self.heading:
            return
        if rebuild or taxi.heading != self.heading:
            self.heading = taxi.heading
            c.delete("taxi-icon")
            self.aircraft(taxi.heading)
        else:
            c.tag_raise("taxi-icon")
        c.tag_raise("taxi-compass")
        c.tag_raise("hud")

    def scenery(self):
        c = self.canvas
        width, height, z = self.view
        c.delete("taxi-world")
        tag = "taxi-world"
        visible = []
        for a, b, metres, parking, name in self.layout.edges:
            x1, y1 = self.project(a)
            x2, y2 = self.project(b)
            size = max(2, metres * z)
            pad = 180 + size / 2
            if (max(x1, x2) < -pad or min(x1, x2) > width + pad
                    or max(y1, y2) < -pad or min(y1, y2) > height + pad):
                continue
            visible.append((x1, y1, x2, y2, parking, name))
            c.create_line(x1, y1, x2, y2, width=size, capstyle="round", fill=ASPHALT, tags=tag)

        for a, b, metres, primary, secondary in self.layout.runways:
            first, last = self.project(a), self.project(b)
            size = max(3, metres * z)
            c.create_line(*first, *last, fill="#202b36", width=size, capstyle="butt", tags=tag)
            c.create_line(*first, *last, fill="#dfe6e7", width=2 if z > .4 else 1, dash=(13, 11), tags=tag)
            for start, end, label in ((first, last, primary), (last, first, secondary)):
                x, y = start
                length = math.dist(start, end) or 1
                dx, dy = (end[0] - x) / length, (end[1] - y) / length
                r = size * .43
                c.create_line(x - dy*r, y + dx*r, x + dy*r, y - dx*r, fill=WHITE, width=2, tags=tag)
                if label:
                    self.badge(x - 18*dx, y - 18*dy, str(label), WHITE, 13, "runway")

        labels = []
        for x1, y1, x2, y2, parking, name in visible:
            c.create_line(x1, y1, x2, y2, width=1 if z < .5 else 1.6, capstyle="round",
                          fill="#b59f63" if parking else GOLD, tags=tag)
            if z > .4 and name and not parking:
                labels.append(((x1+x2)/2, (y1+y2)/2, str(name)))

        # Keep labels legible in dense parking areas and near groups of short links.
        used = []
        for x, y, name in labels:
            if all((x-u)**2 + (y-v)**2 > 82**2 for u, v in used):
                self.badge(x, y, name, "#ffdc72", 12, "taxiway")
                used.append((x, y))
        if z > .85:
            for a, b, name in self.layout.stands:
                x, y = self.project((a, b))
                if (-150 < x < width+150 and -150 < y < height+150 and name
                        and all(abs(x-u) > 42 or abs(y-v) > 20 for u, v in used)):
                    c.create_text(x, y, text=name, fill="#d0e4ed", font=("Segoe UI", -11, "bold"), tags=tag)
                    used.append((x, y))
        for point in self.layout.stops:
            x, y = self.project(point)
            c.create_line(x-6, y+1, x+6, y-1, fill=INK, width=7, tags=tag)
            c.create_line(x-6, y+1, x+6, y-1, fill="#ff8879", width=4, tags=tag)

    def badge(self, x, y, text, color, size, kind):
        c = self.canvas
        tags = ("taxi-world", kind)
        label = c.create_text(x, y, text=text, fill=color, font=("Segoe UI", -size, "bold"), tags=tags)
        left, top, right, bottom = c.bbox(label)
        box = c.create_rectangle(left-4, top-1, right+4, bottom+1, fill=INK, outline="", tags=tags)
        c.tag_lower(box, label)

    def path(self, taxi):
        c = self.canvas
        if taxi.challenge and len(taxi.route) > 1:
            route = [self.project(p) for p in taxi.route]
            c.create_line(*route, dash=(7, 7), width=3, fill=MINT, tags=("taxi-live", "taxi-route"))
            for a, b in zip(route, route[1:]):
                length = math.dist(a, b)
                if length > 70:
                    dx, dy = (b[0]-a[0])/length, (b[1]-a[1])/length
                    for i in range(45, int(length)-20, 110):
                        x, y = a[0]+dx*i, a[1]+dy*i
                        c.create_line(x-6*dx+5*dy, y-6*dy-5*dx, x, y,
                                      x-6*dx-5*dy, y-6*dy+5*dx, fill=MINT, width=3, tags="taxi-live")
        if taxi.trail:
            points = [self.project(p) for p in taxi.trail]
            c.create_line(*points, self.project(self.centre), fill="#7de6d1", width=2.5, tags="taxi-live")

    def checkpoint(self, taxi):
        if not taxi.challenge or taxi.goal is None or len(taxi.route) <= 1:
            return
        c = self.canvas
        w, h, z = self.view
        x, y = self.project(taxi.goal)
        dx, dy = x-w/2, y-h/2
        # Reserve the upper strip for flight information and the north indicator.
        radius = max(12, 12*z)
        margin = radius + 6
        top = min(106, h*.27) if x < 300 or x > w-66 else 0
        clipped = not (margin <= x <= w-margin and margin+top <= y <= h-margin)
        if clipped:
            k = min(1, max(0, w/2-28)/(abs(dx) or 1),
                    max(0, h/2-28-(top if dy < 0 else 0))/(abs(dy) or 1))
            x, y = w/2 + dx*k, h/2 + dy*k
            radius = 14
        tags = ("taxi-live", "taxi-goal")
        c.create_oval(x-radius, y-radius, x+radius, y+radius, outline="#64ffd2", width=3,
                      fill=INK if clipped else "#52ffc8", stipple="" if clipped else "gray25", tags=tags)
        if clipped:
            heading = math.degrees(math.atan2(dx, -dy))
            c.create_polygon(*rotated(((0,-8), (6,5), (0,3), (-6,5)), x, y, heading),
                             fill=MINT, tags=tags)
        elif taxi.won:
            r = radius + 5
            c.create_oval(x-r, y-r, x+r, y+r, outline=WHITE, width=2, tags=tags)

    def aircraft(self, heading):
        c = self.canvas
        w, h, z = self.view
        x, y = w/2, h/2
        size = max(.9, z*.42)
        c.create_polygon(*rotated(PLANE, x+1, y+2, heading, size),
                         fill=INK, outline=INK, width=3, tags="taxi-icon")
        c.create_polygon(*rotated(PLANE, x, y, heading, size), fill="white", outline=INK,
                         width=2, tags=("taxi-icon", "taxi-plane"))

    def compass(self):
        c = self.canvas
        w, h, z = self.view
        tag = "taxi-compass"
        c.delete(tag)
        x = w-30
        c.create_oval(x-19, 12, x+19, 50, fill=INK, outline="#47636b", tags=tag)
        c.create_text(x, 22, text="N", fill=WHITE, font=("Segoe UI", -11, "bold"), tags=tag)
        c.create_polygon(x, 29, x+7, 43, x, 40, x-7, 43, fill=MINT, tags=tag)
        metres = next(n for n in (1000, 500, 200, 100, 50, 20, 10) if n*z <= 112)
        endpoint = 20 + metres*z
        c.create_rectangle(10, h-39, endpoint+10, h-9, fill=INK, outline="", tags=tag)
        c.create_text(20, h-30, anchor="w", text=f"{metres} m", fill=WHITE,
                      font=("Segoe UI", -11, "bold"), tags=tag)
        c.create_line(20, h-21, 20, h-16, endpoint, h-16, endpoint, h-21, fill=WHITE, width=2, tags=tag)
