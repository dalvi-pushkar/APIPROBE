"""Main window and the queue boundary between Tk and background jobs."""

import logging
import queue
import threading
import traceback
import tkinter as tk
from tkinter import messagebox, ttk

from api_probe.core.assertions import evaluate, regex_spans
from api_probe.core.benchmark import run_benchmark
from api_probe.core.http import execute_prepared, prepare
from api_probe.core.validation import Cancelled, InputError, NetworkError, ProbeError
from api_probe.server.demo import DemoServer
from api_probe.storage import DEFAULTS, demo_collection
from .analytics import AnalyticsPanel
from .benchmark import BenchmarkPanel
from .configuration import EnvironmentDialog, SettingsDialog
from .demos import DemoServerPanel, GuidedPanel
from .guided import Walkthrough
from .library import LibraryPanel
from .request import RequestPanel
from .response import ResponsePanel, inspect
from .theme import apply
from .widgets import stretch

LOGGER = logging.getLogger(__name__)


def log_unexpected(context, error):
    frames = traceback.extract_tb(error.__traceback__)
    location = " > ".join(f"{frame.name}:{frame.lineno}" for frame in frames[-5:])
    LOGGER.error("%s failed (%s) at %s", context, type(error).__name__, location or "unknown")


class Jobs:
    """One worker per job type. Only the Tk thread executes result callbacks."""

    def __init__(self):
        self.queue = queue.Queue()
        self.active = {}

    def submit(self, tag, task, receive, failure, progress=None):
        if tag in self.active:
            return None
        stop = threading.Event()
        self.active[tag] = stop, receive, failure, progress

        def worker():
            try:
                result = task(stop, lambda *args: self.queue.put((tag, "progress", args)))
            except Exception as error:
                self.queue.put((tag, "error", error))
            else:
                self.queue.put((tag, "done", result))

        thread = threading.Thread(target=worker, name=f"APIProbe {tag}", daemon=True)
        thread.start()
        return stop

    def poll(self, limit=150):
        for _ in range(limit):
            try:
                tag, kind, value = self.queue.get_nowait()
            except queue.Empty:
                break
            job = self.active[tag]
            if kind == "progress":
                if job[3]:
                    job[3](*value)
            else:
                del self.active[tag]
                job[1 if kind == "done" else 2](value)

    def cancel(self, tag):
        if tag in self.active:
            self.active[tag][0].set()


class MainWindow:
    def __init__(self, root, store):
        self.root, self.store = root, store
        self.current = ""
        self.report = None
        self.after_benchmark = None
        self.jobs = Jobs()
        self.server = DemoServer()
        self.server_busy = False
        self.closing = False
        self.closed = False
        self.environments = {}
        self.colors = apply(root, store.settings["theme"])
        root.title("APIProbe")
        root.minsize(1010, 690)
        width = max(1010, min(1390, root.winfo_screenwidth() - 80))
        height = max(690, min(885, root.winfo_screenheight() - 95))
        root.geometry(f"{width}x{height}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.callback_error
        stretch(root, row=2)
        self.build_navigation()
        self.build_status()
        self.build_workspace()
        self.sync_environments()
        self.show("Request")
        self.root.bind("<Control-Return>", self.shortcut_send)
        self.root.bind("<Control-s>", self.shortcut_save)
        self.root.bind("<Control-n>", self.shortcut_new)
        self.root.after(45, self.poll)
        if store.warnings:
            self.root.after(400, lambda: messagebox.showwarning("Data recovery", "\n".join(store.warnings), parent=root))
        LOGGER.info("APIProbe GUI started")

    def build_navigation(self):
        nav = ttk.Frame(self.root, style="Rail.TFrame", padding=(13, 9))
        nav.grid(row=0, column=0, sticky="ew")
        nav.columnconfigure(6, weight=1)
        brand = ttk.Frame(nav, style="Rail.TFrame")
        brand.grid(row=0, column=0, padx=(0, 18), sticky="w")
        ttk.Label(brand, text=">_", style="Mark.TLabel").grid(row=0, column=0, padx=(0, 8))
        ttk.Label(brand, text="APIProbe", style="Brand.TLabel").grid(row=0, column=1)
        self.navigation = {}
        for column, name in enumerate(("Request", "Benchmark", "Analytics", "Demo Server", "Guided Demo"), 1):
            button = ttk.Button(nav, text=name, style="Nav.TButton", command=lambda tab=name: self.show(tab))
            button.grid(row=0, column=column, padx=(0, 3))
            self.navigation[name] = button
        ttk.Button(nav, text="Settings", command=lambda: SettingsDialog(self), style="TButton").grid(row=0, column=7)
        context = ttk.Frame(self.root, style="Rail.TFrame", padding=(14, 4, 14, 7))
        context.grid(row=1, column=0, sticky="ew")
        context.columnconfigure(0, weight=1)
        self.path = ttk.Label(context, text="HTTP workbench", style="Rail.Quiet.TLabel")
        self.path.grid(row=0, column=0, sticky="w")
        ttk.Label(context, text="Environment", style="Rail.Quiet.TLabel").grid(row=0, column=1, padx=(0, 7))
        self.environment = tk.StringVar()
        self.environment_box = ttk.Combobox(context, textvariable=self.environment, state="readonly", width=19)
        self.environment_box.grid(row=0, column=2)
        self.environment_box.bind("<<ComboboxSelected>>", self.change_environment)
        ttk.Button(context, text="Manage", command=lambda: EnvironmentDialog(self), style="Compact.TButton").grid(
            row=0, column=3, padx=(7, 0))

    def build_status(self):
        bar = ttk.Frame(self.root, style="Rail.TFrame", padding=(12, 5))
        bar.grid(row=3, column=0, sticky="ew")
        bar.columnconfigure(1, weight=1)
        self.indicator = ttk.Label(bar, text="●", style="Rail.green.TLabel")
        self.indicator.grid(row=0, column=0, padx=(0, 7), sticky="w")
        self.status = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status, style="Rail.Quiet.TLabel").grid(row=0, column=1, sticky="w")
        self.spinner = ttk.Progressbar(bar, mode="indeterminate", length=65)
        self.spinner.grid(row=0, column=2, padx=(8, 12))
        self.spinner.grid_remove()
        self.server_text = tk.StringVar(value="Demo server stopped")
        ttk.Label(bar, textvariable=self.server_text, style="Rail.Quiet.TLabel").grid(row=0, column=3, sticky="e")

    def build_workspace(self):
        host = ttk.Frame(self.root)
        host.grid(row=2, column=0, sticky="nsew")
        stretch(host)
        request_host = ttk.Frame(host)
        stretch(request_host, column=2)
        self.library = LibraryPanel(request_host, self)
        self.library.grid(row=0, column=0, sticky="ns")
        ttk.Frame(request_host, style="Line.TFrame", width=1).grid(row=0, column=1, sticky="ns")
        main = ttk.Frame(request_host, padding=(15, 12, 15, 10))
        main.grid(row=0, column=2, sticky="nsew")
        stretch(main)
        self.panes = ttk.Panedwindow(main, orient="vertical")
        self.panes.grid(row=0, column=0, sticky="nsew")
        self.request = RequestPanel(self.panes, self)
        self.response = ResponsePanel(self.panes, self)
        self.panes.add(self.request, weight=1)
        self.panes.add(self.response, weight=2)
        self.panes.bind("<Map>", self.position_sash, add="+")
        self.benchmark = BenchmarkPanel(host, self)
        self.analytics = AnalyticsPanel(host, self)
        self.demo_panel = DemoServerPanel(host, self)
        self.guided = GuidedPanel(host, self)
        self.walkthrough = Walkthrough(self)
        self.workspaces = {"Request": request_host, "Benchmark": self.benchmark, "Analytics": self.analytics,
                           "Demo Server": self.demo_panel, "Guided Demo": self.guided}

    def position_sash(self, _):
        if not getattr(self, "_sash_placed", False):
            self._sash_placed = True
            self.root.after_idle(lambda: self.panes.sashpos(0, max(270, min(329, self.panes.winfo_height() // 2 + 10))))

    def show(self, name):
        if self.current and self.current != name:
            self.workspaces[self.current].grid_remove()
            self.navigation[self.current].configure(style="Nav.TButton")
        self.current = name
        self.navigation[name].configure(style="ActiveNav.TButton")
        self.workspaces[name].grid(row=0, column=0, sticky="nsew")
        self.path.configure(text={"Request": "HTTP workbench", "Benchmark": "Performance testing",
                                  "Analytics": "Performance analysis", "Demo Server": "Local demonstration",
                                  "Guided Demo": "Academic walkthrough"}[name])
        if name == "Analytics":
            self.analytics.invalidate()

    def set_status(self, value, tone="green"):
        self.status.set(str(value)[:132])
        self.indicator.configure(style=f"Rail.{tone}.TLabel")

    def show_error(self, error, *, parent=None):
        self.set_status(error, "red")
        if parent:
            messagebox.showerror("APIProbe", str(error), parent=parent)

    def perform_export(self, export, message):
        try:
            export()
        except (ProbeError, OSError, ValueError) as error:
            self.show_error(error)
        else:
            self.set_status(message)

    def callback_error(self, error_type, error, tb):
        log_unexpected("GUI callback", error)
        self.show_error("An application action failed. See the local APIProbe log for details.")

    def poll(self):
        try:
            self.jobs.poll()
            if self.closing:
                if not self.server_busy:
                    if self.server.port:
                        self.stop_server()
                    else:
                        LOGGER.info("APIProbe GUI shut down")
                        self.closed = True
                        for callback in self.root.tk.call("after", "info"):
                            self.root.after_cancel(callback)
                        self.root.destroy()
            else:
                self.benchmark.tick()
                self.demo_panel.tick()
        finally:
            if not self.closed:
                self.root.after(65, self.poll)

    def sync_environments(self):
        active = self.store.environments["active"]
        self.environments = {"No environment": None}
        for row in self.store.environments["items"]:
            label = row["name"]
            suffix = 2
            while label in self.environments:
                label = f"{row['name']} ({suffix})"
                suffix += 1
            self.environments[label] = row["id"]
        self.environment_box.configure(values=tuple(self.environments))
        self.environment.set(next((label for label, key in self.environments.items() if key == active), "No environment"))

    def change_environment(self, _):
        try:
            selected = self.environments[self.environment.get()]
            self.store.commit("environments", {**self.store.environments, "active": selected})
            self.request.preview.set("")
            self.set_status(f"Environment set to {self.environment.get()}.")
        except ProbeError as error:
            self.sync_environments()
            self.show_error(error)

    def demo_url(self):
        return f"http://127.0.0.1:{self.server.port or self.store.settings['port']}"

    def variables(self):
        return self.store.variables(self.demo_url())

    def jobs_active(self):
        return "request" in self.jobs.active or "benchmark" in self.jobs.active

    def load_request(self, config, title, saved=None):
        self.show("Request")
        self.request.load(config, title, saved)

    def shortcut_send(self, _):
        if self.current == "Request":
            self.send_current()
        return "break"

    def shortcut_new(self, _):
        self.show("Request")
        self.request.clear()
        return "break"

    def shortcut_save(self, _):
        if self.current == "Request":
            self.save_request()
        return "break"

    def save_request(self):
        try:
            config = self.request.config()
            if not config["url"]:
                raise InputError("Enter a URL before saving the request.")
        except ProbeError as error:
            self.show_error(error)
        else:
            self.library.save(config, self.request.saved)

    def send_current(self, callback=None):
        if self.closing or "request" in self.jobs.active:
            self.set_status("A request is in progress. Wait for it or use Cancel.", "orange")
            return
        config = None
        try:
            config = self.request.config()
            prepared = prepare(config, self.variables())
        except InputError as error:
            LOGGER.info("Interactive request rejected during validation")
            self.response.empty(str(error), status="Invalid input", tone="red")
            self.show_error(error)
            if config:
                self.record(config, outcome="Invalid input")
            if callback:
                callback(None, error)
            return
        self.request.send.state(["disabled"])
        self.request.cancel.state(["!disabled"])
        self.spinner.grid()
        self.spinner.start(14)
        self.response.empty("The request worker is waiting for a response.", status="Sending…", tone="blue")
        self.set_status("Request worker active", "blue")

        def task(stop, progress):
            response = execute_prepared(prepared, stop)
            return response, inspect(response), evaluate(config["assertions"], response, stop)

        def complete(result):
            self.request_finished()
            if self.closing:
                return
            if cancelled.is_set():
                failed(Cancelled("Cancelled."))
                return
            response, inspected, tests = result
            saved = self.record(config, response, target=prepared[1])
            self.response.render(response, inspected, tests)
            status = f"HTTP {response.status} {response.reason}  ·  {response.elapsed_ms:.1f} ms"
            self.set_status(status if saved else status + "  ·  history write failed",
                            "green" if saved and response.success else "orange")
            if callback:
                callback(response, None)

        def failed(error):
            self.request_finished()
            if self.closing:
                return
            if isinstance(error, Cancelled) or cancelled.is_set():
                error = Cancelled("Cancelled.")
                LOGGER.info("Interactive request cancelled")
                self.response.empty("The request was cancelled. Its result was discarded.", status="Cancelled", tone="orange")
                self.set_status("Request cancelled.", "orange")
            elif isinstance(error, NetworkError):
                self.record(config, outcome="Network error", elapsed=error.elapsed_ms, target=prepared[1])
                self.response.empty(str(error), status="Network error", tone="red")
                self.show_error(error)
            else:
                log_unexpected("Request", error)
                self.response.empty("See the application log for details.", status="Request failed", tone="red")
                self.show_error("An unexpected request error occurred.")
            if callback:
                callback(None, error)

        cancelled = self.jobs.submit("request", task, complete, failed)

    def request_finished(self):
        self.request.send.state(["!disabled"])
        self.request.cancel.state(["disabled"])
        self.spinner.stop()
        self.spinner.grid_remove()

    def cancel_request(self):
        self.jobs.cancel("request")
        self.request.cancel.state(["disabled"])
        self.set_status("Cancelling when the current network operation returns…", "orange")

    def record(self, config, response=None, **details):
        try:
            self.store.add_history(config, response, **details)
        except ProbeError as error:
            self.show_error(error)
            return False
        else:
            self.library.refresh_history()
            self.analytics.invalidate()
            return True

    def find_regex(self, pattern, content, exact, complete, failure):
        if "search" in self.jobs.active:
            failure(InputError("A search is already running. Try again in a moment."))
            return
        self.jobs.submit("search", lambda stop, progress: regex_spans(pattern, content, exact), complete, failure)

    def run_benchmark(self, validated, target):
        def complete(report):
            if self.closing:
                return
            self.report = report
            self.benchmark.finish(report)
            self.analytics.invalidate()
            self.set_status("Benchmark cancelled. Partial results are available." if report["cancelled"] else
                            "Benchmark finished. Trial metrics and exports are available.")
            after = self.after_benchmark
            self.after_benchmark = None
            if after:
                after(report)

        def failure(error):
            if self.closing:
                return
            self.benchmark.finish()
            log_unexpected("Benchmark", error)
            self.show_error("The benchmark failed. See the application log.")
            after = self.after_benchmark
            self.after_benchmark = None
            if after:
                after(None)

        return self.jobs.submit("benchmark", lambda stop, progress: run_benchmark(*validated, stop, progress,
                                                                                 target_label=target),
                                complete, failure, self.benchmark.progress)

    def start_server(self, port, *, ready=None, failure=None):
        if self.server_busy or self.server.port:
            return
        self.server_busy = True
        self.set_status(f"Starting demo server on port {port}…", "blue")

        def complete(actual):
            self.server_busy = False
            if not self.closing:
                self.demo_panel.port.set(str(actual))
                self.server_text.set(f"Demo server  ·  127.0.0.1:{actual}")
                self.set_status(f"Local demo server is running on port {actual}.")
                if ready:
                    ready()

        def failed(error):
            self.server_busy = False
            if not self.closing:
                if isinstance(error, ProbeError):
                    self.show_error(error)
                else:
                    log_unexpected("Demo server startup", error)
                    self.show_error("The demo server could not start.")
                if failure:
                    failure(error)

        self.jobs.submit("server", lambda stop, progress: self.server.start(port), complete, failed)

    def stop_server(self):
        if self.server_busy or not self.server.port:
            return
        self.server_busy = True

        def complete(_):
            self.server_busy = False
            self.server_text.set("Demo server stopped")
            self.set_status("Demo server stopped.")

        def failed(error):
            self.server_busy = False
            log_unexpected("Demo server shutdown", error)
            self.show_error("The demo server could not stop.")

        self.jobs.submit("server", lambda stop, progress: self.server.stop(), complete, failed)

    def run_scenario(self, index):
        self.walkthrough.start(index)

    def apply_settings(self, settings):
        self.store.commit("settings", settings)
        if len(self.store.history) > settings["history_limit"]:
            self.store.commit("history", self.store.history[:settings["history_limit"]])
        self.colors = apply(self.root, settings["theme"])
        self.request.recolor()
        self.response.recolor()
        self.demo_panel.recolor()
        self.library.refresh_history()
        self.library.recolor()
        if not self.server.port:
            self.demo_panel.port.set(str(settings["port"]))
        if "benchmark" not in self.jobs.active:
            self.benchmark.defaults()
        self.analytics.invalidate()
        self.set_status("Settings saved.")

    def clear_data(self):
        self.store.commit("history", [])
        self.store.commit("collections", [demo_collection()])
        self.store.commit("environments", {"active": "demo", "items": [
            {"id": "demo", "name": "Local Demo", "variables": {"base_url": "http://127.0.0.1:8080", "api_version": "v1"}},
        ]})
        self.store.secrets.clear()
        self.server.reset_students()
        self.server.clear_logs()
        self.apply_settings(DEFAULTS)
        self.sync_environments()
        self.library.refresh_collections()
        self.benchmark.reset()
        self.request.clear()
        self.response.empty("Send a request to inspect its response here.")
        self.set_status("Application data cleared. Built-in samples restored.")

    def close(self):
        if not self.closing:
            self.closing = True
            for tag in ("request", "benchmark", "search"):
                self.jobs.cancel(tag)
            if self.walkthrough.reserved_port:
                self.walkthrough.reserved_port.close()
            self.set_status("Closing APIProbe…")
