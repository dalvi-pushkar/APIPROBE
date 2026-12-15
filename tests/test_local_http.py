"""Integration tests with real, ephemeral loopback HTTP servers."""

from concurrent.futures import ThreadPoolExecutor
import json
import socket
from threading import Event, Timer
from time import perf_counter
import unittest

from api_probe.core.benchmark import prepare_benchmark, run_benchmark
from api_probe.core.http import execute, request_config
from api_probe.core.validation import InputError, NetworkError, ProbeError
from api_probe.server.demo import DemoServer


class LocalServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = DemoServer()
        cls.base = f"http://127.0.0.1:{cls.server.start(0)}"
        cls.addClassCleanup(cls.server.stop)

    def setUp(self):
        self.server.reset_students()

    def request(self, path, method="GET", data=None, **options):
        config = request_config(method, self.base + path, **options)
        if data is not None:
            config.update(body_type="JSON", body=json.dumps(data))
        return execute(config)

    def test_get_health_and_students(self):
        health = self.request("/health")
        self.assertEqual(health.status, 200)
        self.assertEqual(json.loads(health.text())["status"], "ok")
        students = self.request("/students")
        self.assertEqual(len(json.loads(students.text())), 5)
        self.assertIn("application/json", students.content_type)

    def test_post_put_patch_delete_student(self):
        created = self.request("/students", "POST", {"name": "Riya Das", "course": "MCA", "year": 1})
        self.assertEqual(created.status, 201)
        path = created.headers["Location"]
        self.assertEqual(json.loads(self.request(path).text())["name"], "Riya Das")
        replaced = self.request(path, "PUT", {"name": "Riya Das", "course": "BCA", "year": 2})
        self.assertEqual(json.loads(replaced.text())["course"], "BCA")
        patched = self.request(path, "PATCH", {"year": 3})
        self.assertEqual(json.loads(patched.text())["year"], 3)
        self.assertEqual(self.request(path, "DELETE").status, 204)
        self.assertEqual(self.request(path).status, 404)

    def test_http_errors_are_responses(self):
        self.assertEqual(self.request("/notfound").status, 404)
        failure = self.request("/error")
        self.assertEqual(failure.status, 500)
        self.assertIn("error", json.loads(failure.text()))
        self.assertFalse(failure.success)
        self.assertEqual(self.request("/students", "POST", {"name": "Missing required fields"}).status, 400)
        self.assertEqual(self.request("/health", "PATCH", {"anything": 1}).status, 405)

    def test_head_options_and_redirects(self):
        head = self.request("/health", "HEAD")
        self.assertEqual((head.status, head.size), (200, 0))
        options = self.request("/students/1", "OPTIONS")
        self.assertEqual(options.status, 204)
        self.assertIn("PATCH", options.headers["Allow"])
        follow = self.request("/redirect")
        self.assertEqual(follow.url, self.base + "/health")
        self.assertEqual(follow.redirects[0][0], 302)
        self.assertEqual(self.request("/redirect", redirects=False).status, 302)

    def test_supported_bodies_and_authentication(self):
        config = request_config("POST", self.base + "/echo", body_type="Form", body="a=hello+world&a=second",
                                auth_type="Bearer", token="demo-token")
        result = json.loads(execute(config).text())
        self.assertEqual(result["body"], "a=hello+world&a=second")
        self.assertEqual(result["headers"]["Authorization"], "<redacted>")
        basic = self.request("/headers", auth_type="Basic", username="student", password="demo")
        self.assertEqual(basic.request["headers"]["Authorization"], "<redacted>")
        text = self.request("/echo", "POST", body_type="Text", body="Hello, 世界")
        self.assertEqual(json.loads(text.text())["body"], "Hello, 世界")

    def test_slow_response_and_timeout(self):
        result = self.request("/slow?delay=0.15")
        self.assertGreaterEqual(result.elapsed_ms, 120)
        with self.assertRaises(NetworkError) as caught:
            self.request("/slow?delay=0.35", timeout=0.1)
        self.assertEqual(caught.exception.kind, "timeout")

    def test_connection_failure(self):
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
            with self.assertRaises(NetworkError) as caught:
                execute(request_config(url=f"http://127.0.0.1:{port}/health", timeout=4))
        self.assertEqual(caught.exception.kind, "connection")

    def test_concurrent_requests_overlap(self):
        started = perf_counter()
        with ThreadPoolExecutor(max_workers=4) as pool:
            status = list(pool.map(lambda _: self.request("/slow?delay=0.2").status, range(4)))
        self.assertEqual(status, [200] * 4)
        self.assertLess(perf_counter() - started, 0.75)

    def test_port_conflict(self):
        another = DemoServer()
        with self.assertRaises(ProbeError):
            another.start(self.server.port)

    def test_sequential_and_concurrent_comparison(self):
        prepared = prepare_benchmark(request_config(url=self.base + "/slow?delay=0.13"), {}, 8, 4, "Comparison")
        report = run_benchmark(*prepared)
        sequential, concurrent = report["runs"]
        self.assertEqual((sequential["workers"], concurrent["workers"]), (1, 4))
        self.assertEqual([trial["metrics"]["success"] for trial in report["runs"]], [8, 8])
        self.assertEqual([row["index"] for row in concurrent["samples"]], list(range(1, 9)))
        self.assertGreater(report["speedup"], 1.5)

    def test_http_and_network_benchmark_failures(self):
        args = prepare_benchmark(request_config(url=self.base + "/error"), {}, 4, 2, "Concurrent")
        http_result = run_benchmark(*args)["runs"][0]["metrics"]
        self.assertEqual((http_result["http_errors"], http_result["network_errors"]), (4, 0))
        self.assertIsNotNone(http_result["mean"])
        args = prepare_benchmark(request_config(url=self.base + "/slow?delay=0.3", timeout=0.1), {}, 2, 2, "Concurrent")
        network_result = run_benchmark(*args)["runs"][0]["metrics"]
        self.assertEqual((network_result["network_errors"], network_result["failure_pct"]), (2, 100.0))
        self.assertIsNone(network_result["mean"])

    def test_benchmark_cancellation_stops_before_completion(self):
        stop = Event()
        timer = Timer(0.27, stop.set)
        self.addCleanup(timer.cancel)
        args = prepare_benchmark(request_config(url=self.base + "/slow?delay=0.12"), {}, 20, 2, "Sequential")
        timer.start()
        report = run_benchmark(*args, stop=stop)
        self.assertTrue(report["cancelled"])
        self.assertLess(report["runs"][0]["metrics"]["completed"], 20)
        self.assertIsNone(report["speedup"])

    def test_benchmark_rejects_unsafe_methods_and_limits(self):
        with self.assertRaises(InputError):
            prepare_benchmark(request_config("DELETE", self.base), {}, 10, 1, "Sequential")
        with self.assertRaises(InputError):
            prepare_benchmark(request_config(url=self.base), {}, 121, 13, "Concurrent")
