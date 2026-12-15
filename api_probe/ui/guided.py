"""Execute the guided scenarios through real request and benchmark flows."""

import socket
from copy import deepcopy

from api_probe.core.http import request_config
from api_probe.core.validation import Cancelled, NetworkError
from api_probe.storage import ident


class Walkthrough:
    def __init__(self, app):
        self.app = app
        self.active = False
        self.reserved_port = None

    def start(self, index):
        if self.active or self.app.jobs_active() or self.app.server_busy:
            self.app.set_status("Finish the active request, benchmark or scenario first.")
            return
        self.active = True
        self.app.guided.detail.set("Running scenario…")

        def begin():
            actions = (self.get_students, self.create_student, self.errors, self.slow, self.compare,
                       self.regex, self.statistics, self.files)
            actions[index]()

        if self.app.server.port:
            begin()
        else:
            self.app.start_server(self.app.store.settings["port"], ready=begin, failure=self.failed)

    def finish(self, text):
        if self.reserved_port:
            self.reserved_port.close()
            self.reserved_port = None
        self.active = False
        self.app.guided.detail.set(text)
        self.app.set_status(text)

    def failed(self, error):
        self.finish(str(error))

    def send(self, method, path, title, *, body="", assertions=None, callback=None, absolute=False):
        url = path if absolute else "{{demo_url}}" + path
        config = request_config(method, url, timeout=8, body_type="JSON" if body else "None",
                                body=body, assertions=assertions or [])
        self.app.load_request(config, title)
        self.app.send_current(callback or self.present)

    def present(self, response, error):
        if error:
            self.failed(error)
        else:
            self.finish(f"Received HTTP {response.status} in {response.elapsed_ms:.1f} ms.")

    def get_students(self):
        self.send("GET", "/students", "Get all students", assertions=[
            {"kind": "Status code", "path": "", "expected": "200"},
            {"kind": "JSON field exists", "path": "0.name", "expected": ""},
        ])

    def create_student(self):
        def after_create(response, error):
            if error or response.status != 201:
                self.finish(str(error) if error else f"Create student returned HTTP {response.status}.")
                return
            self.app.root.after(220, lambda: self.send("GET", "/students", "Students after POST"))

        self.send("POST", "/students", "Create student",
                  body='{"name": "Ira Mehta", "course": "MCA", "year": 1}', callback=after_create)

    def errors(self):
        self.reserved_port = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.reserved_port.bind(("127.0.0.1", 0))
        port = self.reserved_port.getsockname()[1]
        cases = iter((
            ("GET", "ftp://127.0.0.1/students", "Invalid URL", "", True),
            ("POST", "/students", "Malformed JSON", '{"name":', False),
            ("GET", f"http://127.0.0.1:{port}/health", "Connection failure", "", True),
            ("GET", "/notfound", "HTTP 404 response", "", False),
            ("GET", "/error", "HTTP 500 response", "", False),
        ))
        outcomes = []

        def step(response=None, error=None):
            if isinstance(error, Cancelled):
                self.failed(error)
                return
            if error is not None:
                outcomes.append("connection failure" if isinstance(error, NetworkError) else "validation failure")
            if response is not None:
                outcomes.append(f"HTTP {response.status}")
            item = next(cases, None)
            if item is None:
                self.finish("Observed " + ", ".join(outcomes) + ". HTTP errors have inspectable response bodies.")
                return
            method, path, title, body, absolute = item
            self.app.root.after(160, lambda: self.send(method, path, title, body=body, absolute=absolute, callback=step))

        step()

    def slow(self):
        self.send("GET", "/slow?delay=2", "Delayed response")
        self.app.set_status("The request worker is running. Try switching workspaces while it waits.")

    def compare(self, done=None):
        bench = self.app.benchmark
        bench.url.set("{{demo_url}}/slow?delay=0.2")
        bench.mode.set("Comparison")
        bench.method.set("GET")
        bench.count.set("8")
        bench.workers.set("4")
        bench.timeout.set("5")
        bench.params, bench.headers = [], []
        self.app.after_benchmark = done or self.compared
        self.app.show("Benchmark")
        bench.start()

    def compared(self, report):
        if report is None or report["speedup"] is None:
            self.finish("Comparison ended without a complete speedup measurement.")
            return
        self.app.analytics.chart.set("Sequential vs concurrent")
        self.finish(f"Measured {report['speedup']:.2f}× speedup. Select View charts to compare trial wall times.")

    def regex(self):
        def search(response, error):
            self.present(response, error)
            if not error:
                panel = self.app.response
                panel.tabs.select(0)
                panel.query.set(r'"name"\s*:\s*"[^"]+"')
                panel.regex.set(True)
                self.app.root.after(90, panel.search)

        self.send("GET", "/students", "Regex search in student JSON", callback=search)
        self.app.request.preview_url()

    def statistics(self):
        def view(report):
            self.compared(report)
            self.app.show("Analytics")

        def collected(response, error):
            if error:
                self.failed(error)
            else:
                self.compare(view)

        self.send("GET", "/health", "Health check for analytics", callback=collected)

    def files(self):
        config = request_config("GET", "{{demo_url}}/health")
        entries = deepcopy(self.app.store.collections)
        collection = next((item for item in entries if item["name"] == "Academic Walkthrough"), None)
        if collection is None:
            collection = {"id": ident(), "name": "Academic Walkthrough", "requests": []}
            entries.append(collection)
        request = next((item for item in collection["requests"] if item["name"] == "Saved Health Check"), None)
        if request is None:
            request = {"id": ident(), "name": "Saved Health Check", "config": config}
            collection["requests"].append(request)
        if not self.app.library.commit(entries, "r:" + request["id"]):
            self.finish("The walkthrough collection could not be saved.")
            return

        def export(response, error):
            if error:
                self.failed(error)
                return
            self.finish("Saved the collection and wrote a history record. Choose where to export the CSV.")
            self.app.library.tabs.select(1)
            self.app.root.after(180, lambda: self.app.library.export_history("csv", unfiltered=True))

        self.app.load_request(config, request["name"], (collection["id"], request["id"]))
        self.app.send_current(export)
