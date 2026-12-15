"""Bounded, loopback-only HTTP service for classroom demonstrations."""

import json
import logging
import threading
from collections import deque
from copy import deepcopy
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit

from api_probe.core.http import SENSITIVE
from api_probe.core.validation import InputError, ProbeError, bounded, parse_json

LOGGER = logging.getLogger(__name__)
FIELDS = {"name", "course", "year"}
SAMPLES = (
    {"id": 1, "name": "Aarav Shah", "course": "MCA", "year": 1},
    {"id": 2, "name": "Mira Fernandes", "course": "MCA", "year": 2},
    {"id": 3, "name": "Kabir Rao", "course": "BSc Computer Science", "year": 3},
    {"id": 4, "name": "Ananya Nair", "course": "MSc Data Science", "year": 1},
    {"id": 5, "name": "Zoya Kulkarni", "course": "BCA", "year": 2},
)
METHODS = "GET, HEAD, OPTIONS, POST, PUT, PATCH, DELETE"
MAX_PAYLOAD = 64 * 1024


class StudentStore:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.rows = {row["id"]: deepcopy(row) for row in SAMPLES}
            self.next_id = len(self.rows) + 1

    def read(self, student_id=None):
        with self.lock:
            return deepcopy(self.rows.get(student_id) if student_id is not None else list(self.rows.values()))

    def change(self, method, student_id, fields=None):
        with self.lock:
            if method == "POST":
                if len(self.rows) >= 1000:
                    return 409, {"error": "The demo store is full. Reset the sample data."}
                row = {"id": self.next_id, **fields}
                self.rows[self.next_id] = row
                self.next_id += 1
                return 201, row.copy()
            if student_id not in self.rows:
                return 404, {"error": "Student not found."}
            if method == "DELETE":
                del self.rows[student_id]
                return 204, None
            self.rows[student_id] = {**self.rows[student_id], **fields}
            return 200, self.rows[student_id].copy()


class DemoHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, port):
        self.students = StudentStore()
        self.access = threading.Lock()
        self.logs = deque(maxlen=400)
        self.count = 0
        self.slots = threading.BoundedSemaphore(24)
        super().__init__(("127.0.0.1", port), DemoHandler)

    def process_request(self, request, client_address):
        if self.slots.acquire(blocking=False):
            try:
                super().process_request(request, client_address)
            except BaseException:
                self.slots.release()
                raise
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        LOGGER.error("Unexpected demo handler failure", exc_info=True)

    def record(self, method, route, code):
        stamp = datetime.now().strftime("%H:%M:%S")
        with self.access:
            self.count += 1
            self.logs.append(f"{stamp}    {method:<7}  {route:<18}  {code}")


class DemoHandler(BaseHTTPRequestHandler):
    server_version = "APIProbe-Demo/1.0"

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, format, *args):
        # The application records only known routes and status codes.
        pass

    def send_error(self, code, message=None, explain=None):
        self.reply(code, {"error": self.responses.get(code, ("HTTP error",))[0]}, "/unsupported")

    def reply(self, code, document, route, headers=None):
        payload = b"" if document is None else json.dumps(document, ensure_ascii=True).encode("utf-8")
        self.server.record(self.command if self.command in METHODS.split(", ") else "OTHER", route, code)
        try:
            self.send_response(code)
            if document is not None:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD" and payload:
                self.wfile.write(payload)
        except (ConnectionError, TimeoutError):
            LOGGER.debug("A demo client disconnected before the response finished.")

    def incoming(self):
        if self.headers.get("Transfer-Encoding"):
            raise InputError("Chunked request bodies are unsupported by the demo server.")
        length = bounded(self.headers.get("Content-Length", "0"), 0, MAX_PAYLOAD, "Content length")
        try:
            return self.rfile.read(length).decode("utf-8")
        except (UnicodeDecodeError, TimeoutError) as error:
            raise InputError("Send a complete UTF-8 request body.") from error

    def route(self):
        self.close_connection = True
        try:
            parsed = urlsplit(self.path)
            path = parsed.path.rstrip("/") or "/"
            segments = path.strip("/").split("/")
            if len(segments) in (1, 2) and segments[0] == "students":
                student_id = None
                if len(segments) == 2:
                    label = segments[1]
                    if not (label.isascii() and label.isdecimal() and len(label) <= 10):
                        return self.reply(404, {"error": "Student not found."}, "/students/{id}")
                    student_id = int(label)
                return self.students(student_id)
            if self.command == "OPTIONS":
                return self.reply(204, None, "/options", {"Allow": METHODS})
            if path == "/echo":
                if self.command != "POST":
                    return self.method_error("/echo", "POST, OPTIONS")
                text = self.incoming()
                if "json" in self.headers.get("Content-Type", ""):
                    payload = parse_json(text)
                else:
                    payload = text
                return self.reply(200, {"method": "POST", "headers": self.selected_headers(), "body": payload}, path)
            read_routes = {"/health", "/slow", "/error", "/notfound", "/large", "/headers", "/redirect"}
            if path not in read_routes:
                return self.reply(404, {"error": "Endpoint not found."}, "/unknown")
            if self.command not in ("GET", "HEAD"):
                return self.method_error(path, "GET, HEAD, OPTIONS")
            return self.read_route(path, parse_qs(parsed.query, max_num_fields=50))
        except (InputError, ValueError) as error:
            return self.reply(400, {"error": str(error)}, "/invalid")

    def method_error(self, route, allowed):
        return self.reply(405, {"error": "Method not allowed."}, route, {"Allow": allowed})

    def selected_headers(self):
        selected = {"accept", "content-type", "user-agent", "x-demo-label"}
        return {key: "<redacted>" if SENSITIVE.search(key) else value
                for key, value in self.headers.items() if key.lower() in selected or SENSITIVE.search(key)}

    def read_route(self, path, query):
        if path == "/health":
            return self.reply(200, {"status": "ok", "service": "APIProbe Demo"}, path)
        if path == "/slow":
            delay = bounded(query.get("delay", ["0.25"])[0], 0, 3, "Delay in seconds", float)
            sleep(delay)
            return self.reply(200, {"status": "ok", "delay_seconds": delay}, path)
        if path == "/error":
            return self.reply(500, {"error": "Intentional demonstration server error."}, path)
        if path == "/notfound":
            return self.reply(404, {"error": "Intentional demonstration missing resource."}, path)
        if path == "/large":
            count = bounded(query.get("count", ["1500"])[0], 1, 3000, "Row count")
            rows = [{"id": index, "name": f"Sample Student {index:04}", "course": SAMPLES[index % len(SAMPLES)]["course"]}
                    for index in range(1, count + 1)]
            return self.reply(200, {"count": count, "students": rows}, path)
        if path == "/headers":
            return self.reply(200, {"headers": self.selected_headers()}, path)
        assert path == "/redirect"
        return self.reply(302, {"message": "See /health."}, path, {"Location": "/health"})

    def students(self, student_id):
        route = "/students" if student_id is None else "/students/{id}"
        allowed = ("GET", "HEAD", "OPTIONS", "POST") if student_id is None else (
            "GET", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE",
        )
        if self.command not in allowed:
            return self.method_error(route, ", ".join(allowed))
        if self.command == "OPTIONS":
            return self.reply(204, None, route, {"Allow": ", ".join(allowed)})
        store = self.server.students
        if self.command in ("GET", "HEAD"):
            row = store.read(student_id)
            code, data = (404, {"error": "Student not found."}) if row is None else (200, row)
            return self.reply(code, data, route)
        fields = None if self.command == "DELETE" else self.student_fields()
        code, data = store.change(self.command, student_id, fields)
        headers = {"Location": f"/students/{data['id']}"} if code == 201 else None
        return self.reply(code, data, route, headers)

    def student_fields(self):
        document = parse_json(self.incoming())
        if not isinstance(document, dict) or not document or document.keys() - FIELDS:
            raise InputError("Send an object with name, course and year fields.")
        if self.command != "PATCH" and document.keys() != FIELDS:
            raise InputError("Name, course and year are required.")
        for key, value in document.items():
            valid = (type(value) is int and 1 <= value <= 5) if key == "year" else (
                isinstance(value, str) and 1 <= len(value.strip()) <= 120
            )
            if not valid:
                raise InputError(f"Invalid student field: {key}.")
        return document

    do_GET = do_HEAD = do_OPTIONS = do_POST = do_PUT = do_PATCH = do_DELETE = route


class DemoServer:
    def __init__(self):
        self.httpd = None
        self.thread = None
        self.started = None

    def start(self, port):
        if self.httpd:
            raise ProbeError("The demo server is already running.")
        try:
            self.httpd = DemoHTTPServer(port)
        except OSError as error:
            LOGGER.warning("Demo server bind failed (%s)", type(error).__name__)
            raise ProbeError(f"Port {port} is unavailable. Choose another port.") from error
        self.started = monotonic()
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1},
                                       name="Demo HTTP server", daemon=True)
        self.thread.start()
        LOGGER.info("Demo server started on port %d", self.port)
        return self.port

    @property
    def port(self):
        return self.httpd.server_port if self.httpd else None

    def snapshot(self):
        server, started = self.httpd, self.started
        if not server or started is None:
            return 0, 0, ()
        with server.access:
            return monotonic() - started, server.count, tuple(server.logs)

    def clear_logs(self):
        if self.httpd:
            with self.httpd.access:
                self.httpd.logs.clear()

    def reset_students(self):
        if self.httpd:
            self.httpd.students.reset()

    def stop(self):
        server = self.httpd
        if server:
            server.shutdown()
            server.server_close()
            self.thread.join()
            self.httpd = self.thread = self.started = None
            LOGGER.info("Demo server stopped")
