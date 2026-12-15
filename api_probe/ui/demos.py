"""Demo server controls and executable academic walkthroughs."""

import tkinter as tk
from tkinter import ttk

from api_probe.core.http import request_config
from api_probe.core.validation import InputError, bounded
from .widgets import buttons, color_text, replace_text, section, stretch, text_editor

SCENARIOS = (
    ("HTTP communication", "Send GET /students and inspect the returned JSON list.",
     "Units I and V  ·  HTTP, lists, dictionaries, Tkinter"),
    ("Create a student", "Send a JSON POST, then refresh the student list with GET.",
     "Units I and V  ·  validation, methods, JSON"),
    ("Exception handling", "Run invalid URL, malformed JSON, connection failure, HTTP 404 and HTTP 500 cases.",
     "Units III and V  ·  exceptions, HTTP statuses"),
    ("Multithreading", "Send a two-second request and switch workspaces while it runs.",
     "Unit IV  ·  thread, queue, Tk event loop"),
    ("Sequential vs concurrent", "Run eight requests per trial with four concurrent workers.",
     "Units II and IV  ·  NumPy, threads, wall time"),
    ("Regular expressions", "Resolve {{demo_url}} and highlight matching student names in the JSON.",
     "Unit IV  ·  substitution, response search"),
    ("NumPy and Pandas", "Collect an HTTP response and benchmark samples, then view analytics.",
     "Unit II  ·  arrays, DataFrame filtering, statistics"),
    ("File handling", "Save the health request, record its response, then open the history CSV export.",
     "Unit III  ·  JSON files, atomic writes, CSV"),
)


class DemoServerPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(20, 15))
        self.app = app
        self.port = tk.StringVar(value=str(app.store.settings["port"]))
        self.state = tk.StringVar(value="Stopped")
        self.address = tk.StringVar(value="—")
        self.uptime = tk.StringVar(value="0 s")
        self.count = tk.StringVar(value="0")
        self.last_logs = None
        stretch(self, row=3)
        section(self, "Demo server", "Run the fictional Student API locally for requests, assertions and benchmarks.").grid(
            row=0, column=0, sticky="w", pady=(0, 14))
        controls = ttk.Frame(self, style="Panel.TFrame", padding=12)
        controls.grid(row=1, column=0, sticky="ew")
        ttk.Label(controls, text="Loopback port", style="Panel.Strong.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.port, width=9).grid(row=0, column=1, sticky="w", padx=10)
        actions = ttk.Frame(controls, style="Panel.TFrame")
        actions.grid(row=0, column=2, sticky="w")
        self.start, self.stop, self.reset, _ = buttons(actions, [
            ("Start server", self.start_server, "Accent.TButton"), ("Stop", app.stop_server, "TButton"),
            ("Reset students", self.reset_students, "TButton"), ("Load demo collection", self.load_demo, "TButton"),
        ])
        self.status_label = ttk.Label(controls, textvariable=self.state, style="Panel.muted.TLabel")
        self.status_label.grid(row=0, column=3, sticky="w", padx=13)
        self.stop.state(["disabled"])
        self.reset.state(["disabled"])
        cards = ttk.Frame(self)
        cards.grid(row=2, column=0, sticky="ew", pady=10)
        for index, (label, field) in enumerate((("Server address", self.address), ("Uptime", self.uptime),
                                                 ("Requests received", self.count))):
            cards.columnconfigure(index, weight=1)
            card = ttk.Frame(cards, style="Panel.TFrame", padding=10)
            card.grid(row=0, column=index, sticky="ew", padx=(0, 7) if index < 2 else (0, 0))
            ttk.Label(card, text=label, style="Panel.Quiet.TLabel").grid(sticky="w")
            ttk.Label(card, textvariable=field, style="Panel.Value.TLabel").grid(sticky="w")
        log_panel = ttk.Frame(self, style="Panel.TFrame", padding=10)
        log_panel.grid(row=3, column=0, sticky="nsew")
        stretch(log_panel, row=1)
        ttk.Label(log_panel, text="Server activity", style="Panel.Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(log_panel, text="Clear logs", command=self.clear_logs, style="Compact.TButton").grid(
            row=0, column=0, sticky="e")
        wrap, self.log = text_editor(log_panel, app.colors)
        wrap.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        self.tick()

    def start_server(self):
        try:
            port = bounded(self.port.get(), 1024, 65535, "Demo server port")
        except InputError as error:
            self.app.show_error(error)
        else:
            self.app.start_server(port)

    def reset_students(self):
        self.app.server.reset_students()
        self.app.set_status("The demo student data was restored.")

    def load_demo(self):
        self.app.library.load_demo()
        self.app.show("Request")

    def clear_logs(self):
        self.app.server.clear_logs()
        self.tick()

    def tick(self):
        running = bool(self.app.server.port)
        busy = self.app.server_busy
        uptime, total, lines = self.app.server.snapshot()
        self.state.set("Updating…" if busy else "Running" if running else "Stopped")
        self.status_label.configure(style="Panel.green.TLabel" if running and not busy else "Panel.muted.TLabel")
        if running:
            self.address.set(self.app.demo_url())
        else:
            self.address.set("—")
        self.uptime.set(f"{int(uptime // 60)}m {int(uptime % 60):02d}s" if uptime >= 60 else f"{int(uptime)} s")
        self.count.set(f"{total:,}")
        self.start.state(["disabled"] if running or busy else ["!disabled"])
        self.stop.state(["!disabled"] if running and not busy else ["disabled"])
        self.reset.state(["!disabled"] if running and not busy else ["disabled"])
        if lines != self.last_logs:
            self.last_logs = lines
            replace_text(self.log, "\n".join(lines) or "Start the demo server and send a request to see activity.",
                         readonly=True)
            self.log.see("end")

    def recolor(self):
        color_text(self.log, self.app.colors)


class GuidedPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(20, 15))
        self.app = app
        self.selected = None
        self.cards = []
        self.detail = tk.StringVar(value="Select a scenario to run its live steps.")
        stretch(self, row=1)
        section(self, "Guided demo", "Eight live scenarios for the academic presentation. The local server starts as needed.").grid(
            row=0, column=0, sticky="w", pady=(0, 13))
        grid = ttk.Frame(self)
        grid.grid(row=1, column=0, sticky="nsew")
        for index, (title, explanation, concepts) in enumerate(SCENARIOS):
            row, column = divmod(index, 2)
            grid.columnconfigure(column, weight=1, uniform="demo")
            grid.rowconfigure(row, weight=1)
            card = ttk.Frame(grid, style="Panel.TFrame", padding=(12, 7))
            card.grid(row=row, column=column, sticky="nsew", padx=(0, 7) if column == 0 else (0, 0), pady=(0, 6))
            card.columnconfigure(0, weight=1)
            ttk.Label(card, text=title, style="Panel.Heading.TLabel").grid(row=0, column=0, sticky="w")
            ttk.Button(card, text="Run", command=lambda pick=index: self.app.run_scenario(pick),
                       style="Compact.TButton", width=6).grid(row=0, column=1, sticky="e")
            explanation_widget = ttk.Label(card, text=explanation, style="Panel.TLabel", wraplength=340)
            explanation_widget.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 3))
            ttk.Label(card, text=concepts, style="Panel.Quiet.TLabel").grid(row=2, column=0, columnspan=2, sticky="w")
            card.bind("<Configure>", lambda event, widget=explanation_widget:
                      widget.configure(wraplength=max(150, event.width - 25)))
        ttk.Label(self, textvariable=self.detail, style="Quiet.TLabel", wraplength=950).grid(
            row=2, column=0, sticky="w", pady=(6, 0))
