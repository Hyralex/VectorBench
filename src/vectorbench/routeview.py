"""Flight plan tab and geographic route overlay for the unified map."""

from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import filedialog, ttk

from .flightplan import fetch_simbrief, load_simbrief
from .profile import elapsed_label


class RouteView(ttk.Frame):
    def __init__(self, parent, view):
        super().__init__(parent, padding=8)
        self.view = view
        self.plan = None
        self.pending = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.visible = tk.BooleanVar(self, True)
        self.active = None
        ttk.Label(self, text="SimBrief username or pilot ID").pack(anchor="w")
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(4, 8))
        self.user = ttk.Entry(actions, width=10)
        self.user.pack(side="left", fill="x", expand=True)
        self.user.bind("<Return>", lambda event: self.fetch())
        self.user.bind("<FocusIn>", lambda event: view.begin_text_input())
        self.user.bind("<FocusOut>", lambda event: view.end_text_input())
        self.fetch_button = ttk.Button(actions, text="Fetch", width=6,
                                       command=self.fetch, style="Accent.TButton")
        self.fetch_button.pack(side="left", padx=4)
        self.open_button = ttk.Button(actions, text="Open JSON", width=10, command=self.open_file)
        self.open_button.pack(side="left")
        self.status = ttk.Label(self, wraplength=350, foreground="#f7c470")
        self.status.pack(fill="x")
        self.summary = ttk.Label(self, wraplength=350, foreground="#70eed1")
        self.summary.pack(fill="x", pady=4)
        self.route_text = ttk.Entry(self, state="readonly")
        self.route_text.pack(fill="x")
        options = ttk.Frame(self)
        options.pack(fill="x", pady=6)
        ttk.Checkbutton(options, text="Show route", variable=self.visible).pack(side="left")
        self.fit_button = ttk.Button(options, text="Fit route", state="disabled", command=self.fit)
        self.fit_button.pack(side="right")
        self.details = ttk.Label(self, wraplength=350, foreground="#afc7d3")
        self.details.pack(side="bottom", fill="x", pady=4)
        style = ttk.Style(self)
        style.configure("Plan.Treeview", fieldbackground="#152a38", background="#152a38",
                        foreground="#e1ebf2", rowheight=26)
        style.map("Plan.Treeview", background=[("selected", "#146574")])
        self.table = ttk.Treeview(self, columns=("fix", "alt", "time"), show="headings",
                                  selectmode="browse", style="Plan.Treeview", height=5)
        for column, title, width in (("fix", "Waypoint", 125), ("alt", "Feet MSL", 85), ("time", "Elapsed", 95)):
            self.table.heading(column, text=title)
            self.table.column(column, width=width, anchor="w" if column == "fix" else "center")
        self.table.tag_configure("gap", foreground="#ffbe67")
        self.table.tag_configure("active", foreground="#70eed1")
        scroll = ttk.Scrollbar(self, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.show_details)

    @property
    def selected_index(self):
        selected = self.table.selection()
        return int(selected[0]) if selected else 1

    def show_details(self, event=None):
        if self.plan:
            fix = self.plan.points[self.selected_index]
            location = f"{fix.latitude:.5f}°, {fix.longitude:.5f}°" if fix.valid else "Route gap"
            self.details.configure(text=f"{fix.ident} · {location}")

    def fetch(self):
        self.start(fetch_simbrief, self.user.get())

    def open_file(self):
        self.view.tick()
        path = filedialog.askopenfilename(parent=self, title="Open SimBrief dispatch",
                                          filetypes=[("SimBrief JSON", "*.json")])
        self.view.previous = self.view.clock()
        if path:
            self.start(load_simbrief, path)

    def start(self, loader, source):
        if self.pending is not None:
            return
        self.status.configure(text="Loading dispatch…")
        self.fetch_button.state(["disabled"])
        self.open_button.state(["disabled"])
        airports = self.view.database.airports if self.view.database else {}
        self.pending = self.worker.submit(loader, source, airports)

    def poll(self):
        if self.pending is not None and self.pending.done():
            task, self.pending = self.pending, None
            self.fetch_button.state(["!disabled"])
            self.open_button.state(["!disabled"])
            try:
                plan = task.result()
            except Exception as error:
                self.status.configure(text=str(error)[:180])
            else:
                self.set_plan(plan)
        index = self.view.model.nav.index
        if self.plan and index != self.active:
            if self.active is not None:
                self.table.item(str(self.active), tags=())
                if index is not None and self.selected_index == self.active:
                    self.table.selection_set(str(index))
                    self.table.see(str(index))
            self.active = index
            if index is not None:
                self.table.item(str(index), tags=("active",))

    def set_plan(self, plan):
        if self.view.replace_plan(plan) is False:
            self.status.configure(text="Kept the current plan.")
            return
        self.active = None
        self.plan = plan
        departure = f"{plan.origin} {plan.departure_runway}".strip()
        arrival = f"{plan.destination} {plan.arrival_runway}".strip()
        cruise = f"{plan.cruise_ft:,.0f} ft" if plan.cruise_ft is not None else ""
        self.summary.configure(text=" · ".join(filter(None, (f"{departure} → {arrival}", plan.callsign, cruise))))
        self.route_text.configure(state="normal")
        self.route_text.delete(0, "end")
        self.route_text.insert(0, plan.route)
        self.route_text.configure(state="readonly")
        self.table.delete(*self.table.get_children())
        for i, fix in enumerate(plan.points):
            label = fix.ident if fix.valid else f"Gap · {fix.ident}"
            altitude = f"{fix.altitude:,.0f}" if fix.altitude is not None else "—"
            time = elapsed_label(fix.seconds) if fix.seconds is not None else "—"
            self.table.insert("", "end", iid=str(i), values=(label, altitude, time),
                              tags=() if fix.valid else ("gap",))
        self.table.selection_set("1")
        self.show_details()
        gap = any(not fix.valid for fix in plan.points)
        self.status.configure(text="Incomplete route · check gaps in the waypoint list." if gap else "")
        self.fit_button.state(["!disabled"])
        self.fit()

    def fit(self):
        if self.plan:
            self.visible.set(True)
            self.view.map.fit([(p.latitude, p.longitude) for p in self.plan.points if p.valid])

    def draw(self, project, size):
        if not self.plan or not self.visible.get():
            return
        canvas = self.view.canvas
        width, height = canvas.winfo_width(), canvas.winfo_height()
        prior = None
        markers = []
        for i, fix in enumerate(self.plan.points):
            if not fix.valid:
                prior = None
                continue
            x, y = project(fix.latitude, fix.longitude)
            if prior and abs(x-prior[0]) < size/2:
                color = "#a743b8" if self.active is None or i > self.active else "#786c81"
                canvas.create_line(*prior, x, y, fill=color, width=3, dash=(8, 4), tags="route-leg")
            if i == self.active:
                origin = project(*self.view.model.nav.origin)
                if abs(x-origin[0]) < size/2:
                    canvas.create_line(*origin, x, y, fill="#c22469", width=4, tags="active-leg")
            prior = x, y
            if 0 <= x <= width and 0 <= y <= height:
                emphasis = i in (0, len(self.plan.points)-1, self.active)
                markers.append((emphasis, x, y, fix.ident))
        labels = []
        for emphasis, x, y, ident in sorted(markers, reverse=True):
            radius = 5 if emphasis else 3
            canvas.create_oval(x-radius, y-radius, x+radius, y+radius, fill="#a743b8",
                               outline="white", tags="route-fix")
            if any(abs(x-u) < 68 and abs(y-v) < 21 for u, v in labels):
                continue
            labels.append((x, y))
            label = canvas.create_text(x, y-13, text=ident, fill="white", tags="route-label")
            box = canvas.create_rectangle(*canvas.bbox(label), fill="#552863", outline="", tags="route-label")
            canvas.tag_lower(box, label)

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
