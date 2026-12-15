"""Configure, monitor and compare two performance trials."""

from time import perf_counter
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from api_probe.analytics import benchmark_frame, export_csv
from api_probe.core.benchmark import METRICS, MODES, is_local, prepare_benchmark
from api_probe.core.http import redact_secrets, request_config, safe_url
from api_probe.core.validation import InputError, SAFE_METHODS
from api_probe.storage import MAX_REQUESTS, MAX_WORKERS, write_json
from .widgets import PRESETS, RowEditor, buttons, clear_tree, section, stretch, tree_table


def format_value(value):
    if value is None:
        return "—"
    return f"{value:,}" if isinstance(value, int) else f"{value:,.2f}"


class BenchmarkPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(20, 15))
        self.app = app
        self.params, self.headers = [], []
        self.job_started = None
        self.stop = None
        self.mode = tk.StringVar(value="Comparison")
        self.method = tk.StringVar(value="GET")
        self.url = tk.StringVar(value="{{demo_url}}/slow?delay=0.2")
        self.count = tk.StringVar()
        self.workers = tk.StringVar()
        self.timeout = tk.StringVar()
        self.state = tk.StringVar(value="Ready")
        self.count_text = tk.StringVar(value="0 completed  ·  0 failed")
        self.wall_text = tk.StringVar(value="0.0 s")
        self.speed_text = tk.StringVar(value="—")
        self.defaults()
        stretch(self, row=3)
        section(self, "Benchmark", "Measure sequential and concurrent HTTP requests against equivalent configurations.").grid(
            row=0, column=0, sticky="w", pady=(0, 13))
        controls = ttk.Frame(self, style="Panel.TFrame", padding=12)
        controls.grid(row=1, column=0, sticky="ew")
        for column in range(4):
            controls.columnconfigure(column, weight=1)
        target = ttk.Frame(controls, style="Panel.TFrame")
        target.grid(row=0, column=0, columnspan=5, sticky="ew", pady=(0, 8))
        target.columnconfigure(2, weight=1)
        ttk.Label(target, text="Target endpoint", style="Panel.Strong.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 10))
        ttk.Combobox(target, values=SAFE_METHODS, textvariable=self.method, state="readonly", width=9).grid(
            row=0, column=1, padx=(0, 8))
        ttk.Entry(target, textvariable=self.url, style="URL.TEntry").grid(row=0, column=2, sticky="ew")
        ttk.Button(target, text="Headers / Params", command=self.edit_options).grid(row=0, column=3, padx=(8, 0))
        entries = (("Mode", self.mode), ("Requests / trial", self.count), ("Workers", self.workers), ("Timeout (s)", self.timeout))
        for index, (label, field) in enumerate(entries):
            ttk.Label(controls, text=label, style="Panel.Quiet.TLabel").grid(row=2, column=index, sticky="w")
            widget = ttk.Combobox(controls, values=MODES, textvariable=field, state="readonly", width=14) if index == 0 else (
                ttk.Entry(controls, textvariable=field, width=10))
            widget.grid(row=3, column=index, sticky="ew", padx=(0, 12), pady=(3, 6))
        actions = ttk.Frame(controls, style="Panel.TFrame")
        actions.grid(row=3, column=4, sticky="e", pady=(3, 6))
        self.start_button, self.stop_button, self.reset_button = buttons(
            actions, [("Start benchmark", self.start, "Accent.TButton"), ("Stop", self.cancel, "TButton"),
                      ("Reset", self.reset, "TButton")])
        self.stop_button.state(["disabled"])
        ttk.Label(controls, style="Panel.Quiet.TLabel", text=(
            f"Benchmark systems you own or have permission to test. Up to {MAX_REQUESTS} requests per trial "
            f"and {MAX_WORKERS} workers."
        )).grid(row=4, column=0, columnspan=5, sticky="w")
        summary = ttk.Frame(self)
        summary.grid(row=2, column=0, sticky="ew", pady=10)
        for index, (label, variable) in enumerate((
            ("Execution status", self.state), ("Requests", self.count_text), ("Elapsed", self.wall_text),
            ("Speedup", self.speed_text),
        )):
            summary.columnconfigure(index, weight=1)
            card = ttk.Frame(summary, style="Panel.TFrame", padding=(9, 5))
            card.grid(row=0, column=index, sticky="ew", padx=(0, 7) if index < 3 else (0, 0))
            ttk.Label(card, text=label, style="Panel.Quiet.TLabel").grid(sticky="w")
            ttk.Label(card, textvariable=variable, style="Panel.Strong.TLabel").grid(sticky="w", pady=(2, 0))
        self.bar = ttk.Progressbar(summary, mode="determinate", maximum=1)
        self.bar.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        results = ttk.Frame(self, style="Panel.TFrame", padding=9)
        stretch(results, row=1)
        results.grid(row=3, column=0, sticky="nsew")
        result_bar = ttk.Frame(results, style="Panel.TFrame")
        result_bar.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        result_bar.columnconfigure(0, weight=1)
        ttk.Label(result_bar, text="Trial metrics", style="Panel.Heading.TLabel").grid(row=0, column=0, sticky="w")
        exports = ttk.Frame(result_bar, style="Panel.TFrame")
        exports.grid(row=0, column=1, sticky="e")
        buttons(exports, [("Export CSV", lambda: self.export("csv"), "Compact.TButton"),
                          ("Export JSON", lambda: self.export("json"), "Compact.TButton"),
                          ("View charts", self.view_charts, "Compact.TButton")])
        wrap, self.table = tree_table(results, (
            ("metric", "Metric", 175, True), ("seq", "Sequential", 100, True),
            ("con", "Concurrent", 100, True), ("delta", "Concurrent − sequential", 150, True),
        ), height=4)
        wrap.grid(row=1, column=0, sticky="nsew")
        ttk.Label(results, text="Latency includes HTTP responses. Higher throughput can coincide with higher individual latency.",
                  style="Panel.Quiet.TLabel", wraplength=760).grid(row=2, column=0, sticky="w", pady=(6, 4))
        self.render(None)

    def defaults(self):
        settings = self.app.store.settings
        self.count.set(str(settings["benchmark_count"]))
        self.workers.set(str(settings["benchmark_workers"]))
        self.timeout.set(str(min(30, settings["timeout"])))

    def edit_options(self):
        window = tk.Toplevel(self)
        window.title("Benchmark headers and query parameters")
        window.transient(self.winfo_toplevel())
        window.geometry("620x310")
        stretch(window)
        tabs = ttk.Notebook(window)
        tabs.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        params = RowEditor(tabs, "Benchmark parameter")
        headers = RowEditor(tabs, "Benchmark header", PRESETS)
        tabs.add(params, text="Params")
        tabs.add(headers, text="Headers")
        params.load(self.params)
        headers.load(self.headers)

        def save():
            self.params, self.headers = params.rows, headers.rows
            window.destroy()

        ttk.Button(window, text="Apply", command=save, style="Accent.TButton").grid(row=1, column=0, sticky="e",
                                                                                    padx=10, pady=(0, 10))
        window.grab_set()

    def start(self):
        if self.stop is not None:
            return
        config = request_config(self.method.get(), self.url.get().strip(), self.timeout.get(),
                                params=self.params, headers=self.headers)
        try:
            validated = prepare_benchmark(config, self.app.variables(), self.count.get(), self.workers.get(), self.mode.get())
        except InputError as error:
            self.app.show_error(error)
            return
        prepared, count, _, mode = validated
        target = redact_secrets(safe_url(prepared[1]), self.app.store.secret_values())
        if not is_local(prepared[1]):
            if not messagebox.askyesno("Confirm benchmark", f"Target: {target}\n\n"
                                       "Confirm that you own this system or have permission to benchmark it.",
                                       parent=self):
                return
        self.job_started = perf_counter()
        self.state.set("Running")
        self.count_text.set("0 completed  ·  0 failed")
        self.speed_text.set("—")
        self.bar.configure(maximum=count * (2 if mode == "Comparison" else 1), value=0)
        self.start_button.state(["disabled"])
        self.reset_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        self.progress_counts = {}
        self.progress(self.mode.get(), 0, 0, 0)
        self.stop = self.app.run_benchmark(validated, target)

    def progress(self, trial, count, failed, elapsed):
        self.progress_counts[trial] = count, failed
        totals = tuple(map(sum, zip(*self.progress_counts.values())))
        self.count_text.set(f"{totals[0]} completed  ·  {totals[1]} failed")
        self.bar.configure(value=totals[0])
        if self.stop is None or not self.stop.is_set():
            self.state.set(trial)

    def tick(self):
        if self.job_started is not None:
            self.wall_text.set(f"{perf_counter() - self.job_started:.1f} s")

    def cancel(self):
        if self.stop is not None:
            self.stop.set()
            self.state.set("Stopping…")
            self.stop_button.state(["disabled"])

    def finish(self, report=None):
        self.tick()
        self.job_started = self.stop = None
        self.start_button.state(["!disabled"])
        self.reset_button.state(["!disabled"])
        self.stop_button.state(["disabled"])
        self.state.set(("Cancelled" if report["cancelled"] else "Complete") if report else "Failed")
        if report:
            speed = report["speedup"]
            self.speed_text.set(f"{speed:.2f}×" if speed is not None else "—")
            self.render(report)

    def render(self, report):
        clear_tree(self.table)
        data = {run["name"]: run["metrics"] for run in report["runs"]} if report else {}
        for label, key in METRICS:
            before = data.get("Sequential", {}).get(key)
            after = data.get("Concurrent", {}).get(key)
            delta = format_value(after - before) if before is not None and after is not None else "—"
            self.table.insert("", "end", values=(label, format_value(before), format_value(after), delta))
        if not report:
            self.table.insert("", 0, values=("Run a benchmark to populate results", "—", "—", "—"))

    def reset(self):
        self.app.report = None
        self.bar.configure(value=0)
        self.state.set("Ready")
        self.wall_text.set("0.0 s")
        self.speed_text.set("—")
        self.count_text.set("0 completed  ·  0 failed")
        self.render(None)
        self.app.analytics.invalidate()

    def export(self, extension):
        report = self.app.report
        if not report:
            self.app.set_status("Run a benchmark before exporting results.")
            return
        path = filedialog.asksaveasfilename(parent=self, title="Export benchmark", defaultextension=f".{extension}",
                                            initialfile=f"benchmark.{extension}")
        if path:
            self.app.perform_export(
                lambda: export_csv(path, benchmark_frame(report)) if extension == "csv" else write_json(path, report),
                "Benchmark report exported.",
            )

    def view_charts(self):
        self.app.analytics.chart.set("Sequential vs concurrent")
        self.app.show("Analytics")
