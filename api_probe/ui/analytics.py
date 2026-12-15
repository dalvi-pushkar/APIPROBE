"""Interactive DataFrame filters and native Matplotlib charts."""

from datetime import date
import tkinter as tk
from tkinter import filedialog, ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import pandas as pd

from api_probe.analytics import CATEGORIES, CHARTS, draw_chart, export_csv, filter_history, history_frame, history_summary
from api_probe.core.validation import METHODS
from .widgets import buttons, section, stretch


class AnalyticsPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(20, 15))
        self.app = app
        self.chart = tk.StringVar(value=CHARTS[0])
        self.method = tk.StringVar(value="All methods")
        self.endpoint = tk.StringVar()
        self.category = tk.StringVar(value=CATEGORIES[0])
        self.start = tk.StringVar()
        self.end = tk.StringVar()
        self.comment = tk.StringVar()
        self.pending = None
        self.data = history_frame([])
        self.summary = history_summary(self.data)
        stretch(self, row=4)
        section(self, "Analytics", "Explore saved request history and the latest benchmark.").grid(
            row=0, column=0, sticky="w", pady=(0, 10))
        self.build_filters()
        cards = ttk.Frame(self)
        cards.grid(row=2, column=0, sticky="ew", pady=(3, 9))
        self.values = {}
        metrics = (
            ("Total requests", "Successful", "Failed", "Success rate", "Unique endpoints"),
            ("Average latency", "Median latency", "Fastest response", "Slowest response"),
        )
        cards.columnconfigure(0, weight=1)
        for row, keys in enumerate(metrics):
            strip = ttk.Frame(cards)
            strip.grid(row=row, column=0, sticky="ew", pady=(0, 4))
            for column, key in enumerate(keys):
                strip.columnconfigure(column, weight=1, uniform="cards")
                card = ttk.Frame(strip, style="Panel.TFrame", padding=(12, 4))
                card.grid(row=0, column=column, sticky="ew", padx=(0, 6) if column < len(keys) - 1 else (0, 0))
                ttk.Label(card, text=key, style="Panel.Quiet.TLabel").grid(sticky="w")
                value = ttk.Label(card, text="—", style="Panel.Value.TLabel")
                value.grid(sticky="w")
                self.values[key] = value
        toolbar = ttk.Frame(self)
        toolbar.grid(row=3, column=0, sticky="ew", pady=(0, 7))
        toolbar.columnconfigure(1, weight=1)
        ttk.Combobox(toolbar, textvariable=self.chart, values=CHARTS, state="readonly", width=31).grid(row=0, column=0)
        exports = ttk.Frame(toolbar)
        exports.grid(row=0, column=2, sticky="e")
        buttons(exports, [("History CSV", lambda: self.export("history"), "Compact.TButton"),
                          ("Summary CSV", lambda: self.export("summary"), "Compact.TButton"),
                          ("Chart PNG", lambda: self.export("chart"), "Compact.TButton")])
        canvas_host = ttk.Frame(self, style="Panel.TFrame")
        canvas_host.grid(row=4, column=0, sticky="nsew")
        stretch(canvas_host)
        self.figure = Figure(figsize=(7, 3), dpi=95, layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.figure, master=canvas_host)
        self.canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")
        ttk.Label(self, textvariable=self.comment, style="Quiet.TLabel").grid(row=5, column=0, sticky="w", pady=(7, 0))
        self.chart.trace_add("write", lambda *_: self.invalidate())

    def build_filters(self):
        filters = ttk.Frame(self)
        filters.grid(row=1, column=0, sticky="ew", pady=(0, 7))
        filters.columnconfigure(1, weight=1)
        specs = (
            ("Method", self.method, ("All methods", *METHODS), 12), ("Endpoint contains", self.endpoint, None, 13),
            ("Status", self.category, CATEGORIES, 13), ("From (UTC date)", self.start, None, 12),
            ("To (UTC date)", self.end, None, 12),
        )
        for column, (label, variable, options, width) in enumerate(specs):
            ttk.Label(filters, text=label, style="Quiet.TLabel").grid(row=0, column=column, sticky="w")
            widget = ttk.Combobox(filters, textvariable=variable, values=options, state="readonly", width=width) if options else (
                ttk.Entry(filters, textvariable=variable, width=width))
            widget.grid(row=1, column=column, sticky="ew", padx=(0, 6), pady=(3, 0))
            variable.trace_add("write", lambda *_: self.invalidate())
        ttk.Button(filters, text="Clear", command=self.clear_filters, style="Compact.TButton").grid(
            row=1, column=5, sticky="e", pady=(3, 0))

    def invalidate(self):
        if self.app.current == "Analytics":
            if self.pending:
                self.after_cancel(self.pending)
            self.pending = self.after(100, self.refresh)

    def clear_filters(self):
        self.method.set("All methods")
        self.category.set(CATEGORIES[0])
        for variable in (self.endpoint, self.start, self.end):
            variable.set("")

    def refresh(self):
        self.pending = None
        try:
            start = date.fromisoformat(self.start.get().strip()) if self.start.get().strip() else ""
            end = date.fromisoformat(self.end.get().strip()) if self.end.get().strip() else ""
            if start and end and start > end:
                raise ValueError("Dates are reversed.")
            self.data = filter_history(history_frame(self.app.store.history), self.method.get(), self.endpoint.get(),
                                       self.category.get(), start, end)
        except (ValueError, OverflowError):
            self.data = history_frame([])
            self.comment.set("Enter a valid UTC date range using YYYY-MM-DD.")
        else:
            self.comment.set("History filters apply to request charts. Benchmark charts use the latest trial. "
                             "Latency includes returned HTTP responses.")
        self.summary = history_summary(self.data)
        for key, value in self.summary.items():
            if value is None:
                label = "—"
            elif key == "Success rate":
                label = f"{value:.1f}%"
            elif key in ("Average latency", "Median latency", "Fastest response", "Slowest response"):
                label = f"{value:,.1f} ms"
            else:
                label = f"{value:,}"
            self.values[key].configure(text=label)
        draw_chart(self.figure, self.chart.get(), self.data, self.app.report, self.app.colors)
        self.canvas.draw_idle()

    def export(self, kind):
        extension = ".png" if kind == "chart" else ".csv"
        path = filedialog.asksaveasfilename(parent=self, title="Export analytics", defaultextension=extension,
                                            initialfile=kind + extension)
        if path:
            self.refresh()

            def save():
                if kind == "chart":
                    self.figure.savefig(path, dpi=160, facecolor=self.app.colors["panel"])
                else:
                    data = self.data if kind == "history" else pd.DataFrame(self.summary.items(), columns=("metric", "value"))
                    export_csv(path, data)

            self.app.perform_export(save, "Analytics export saved.")
