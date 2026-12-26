"""Compact airborne navigation controls."""

from tkinter import ttk

from .navigation import runways


class NavControls(ttk.Frame):
    def __init__(self, parent, view):
        super().__init__(parent)
        self.view = view
        self.layout = None
        self.status = ttk.Label(self, anchor="center", font=("Segoe UI", -12))
        self.status.pack(fill="x")
        row = ttk.Frame(self)
        row.pack(fill="x")
        self.runway = ttk.Combobox(row, state="readonly", width=5)
        self.runway.grid(row=0, column=2, padx=2)
        self.buttons = {}
        for column, label in ((0, "LNAV"), (1, "Direct"), (3, "APP"), (4, "AP off")):
            button = ttk.Button(row, text=label, width=0, command=lambda action=label: self.command(action))
            self.buttons[label] = button
            row.columnconfigure(column, weight=1, uniform="nav")
            button.grid(row=0, column=column, sticky="ew", padx=2)

    def command(self, action):
        self.view.tick()
        nav = self.view.model.nav
        route = self.view.route
        try:
            if action == "AP off":
                nav.disconnect()
            elif action == "APP":
                nav.arm(self.facilities.get(self.runway.get()))
            else:
                nav.engage(route.plan, route.selected_index, direct=action == "Direct")
        except ValueError as exc:
            self.view.deck.error = str(exc)
        else:
            self.view.deck.error = ""
        self.view.canvas.focus_set()
        self.render()

    def render(self):
        model = self.view.model
        nav = model.nav
        layout = self.view.destination or model.taxi.layout
        if self.layout is not layout:
            self.facilities = runways(layout)
            self.layout = layout
            self.runway.configure(values=list(self.facilities))
            if self.runway.get() not in self.facilities:
                self.runway.set(next(iter(self.facilities), ""))
        for label in ("LNAV", "Direct"):
            self.buttons[label].state(["!disabled" if self.view.route.plan else "disabled"])
        self.buttons["APP"].state(["!disabled" if self.facilities and not nav.approach else "disabled"])
        self.buttons["AP off"].state(["!disabled" if nav.active else "disabled"])
        self.runway.state(["disabled" if nav.approach else "!disabled"])
        self.status.configure(text=nav.status or f"HDG · Synthetic ILS {layout.icao}",
                              foreground="#70eed1" if nav.active else "#afc7d3")
