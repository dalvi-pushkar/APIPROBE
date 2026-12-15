"""Request validation, assertion behavior and analytical calculations."""

import unittest

from api_probe.analytics import filter_history, history_frame, history_summary
from api_probe.core.assertions import evaluate, json_field, regex_spans
from api_probe.core.benchmark import summarize
from api_probe.core.http import Response, prepare, request_config
from api_probe.core.validation import InputError, parse_json, resolve, validate_url


class ValidationTests(unittest.TestCase):
    def test_valid_http_urls(self):
        for url in ("https://example.test/path", "http://127.0.0.1:8080", "http://[::1]:8080/health"):
            with self.subTest(url=url):
                self.assertIn(validate_url(url).scheme, {"http", "https"})

    def test_invalid_urls(self):
        for url in ("", "ftp://localhost", "http:///health", "http://localhost:70000", "http://one host/",
                    "http://john:pass@localhost", "http://localhost:0", "http://localhost:"):
            with self.subTest(url=url), self.assertRaises(InputError):
                validate_url(url)

    def test_malformed_json(self):
        for body in ("{bad", '{"test": NaN}', "[1e999]"):
            with self.subTest(body=body), self.assertRaises(InputError):
                parse_json(body)

    def test_environment_replacement_in_all_fields(self):
        data = {"base_url": "http://127.0.0.1:8080", "name": "Ira", "field": "student"}
        row = {"key": "{{field}}", "value": "{{name}}", "enabled": True}
        headers = [{"key": "X-{{field}}", "value": "{{name}}", "enabled": True},
                   {"key": "Accept", "value": "text/plain", "enabled": False}]
        method, url, options = prepare(request_config(
            "POST", "{{base_url}}/echo", params=[row], headers=headers,
            body_type="JSON", body='{"student":"{{ name }}"}',
        ), data)
        self.assertEqual((method, url), ("POST", "http://127.0.0.1:8080/echo"))
        self.assertEqual(options["params"], [("student", "Ira")])
        self.assertEqual(options["headers"], {"X-student": "Ira", "Content-Type": "application/json"})
        self.assertEqual(options["data"], b'{"student":"Ira"}')

    def test_missing_environment_variable(self):
        with self.assertRaisesRegex(InputError, "Undefined environment variable: missing"):
            resolve("{{missing}}/students", {})


class AssertionTests(unittest.TestCase):
    def setUp(self):
        body = b'{"students":[{"name":"Ira","id":3,"active":true,"optional":null}]}'
        self.response = Response(200, "OK", 30, body, len(body), "application/json; charset=utf-8",
                                 "utf-8", "http://localhost", "", {}, (), {}, False)

    def test_pass_fail_status_and_time(self):
        rules = [{"kind": kind, "path": "", "expected": expected} for kind, expected in (
            ("Status code", "200"), ("Status code", "404"), ("Maximum time (ms)", "40"),
            ("Maximum time (ms)", "10"), ("Content type", "application/json"),
        )]
        results = evaluate(rules, self.response)
        self.assertEqual([row["passed"] for row in results], [True, False, True, False, True])
        self.assertEqual(results[1]["actual"], "200")

    def test_regex_rule_and_invalid_pattern(self):
        rules = [{"kind": "Matches regex", "path": "", "expected": regex} for regex in (r'"id":\d+', "[")]
        self.assertEqual([row["passed"] for row in evaluate(rules, self.response)], [True, False])
        self.assertEqual(regex_spans("iras?", "Ira iras", exact_case=False), [[0, 3], [4, 8]])

    def test_json_paths_and_value_types(self):
        rules = [{"kind": kind, "path": f"students[0].{path}", "expected": expected}
                 for kind, path, expected in (
                     ("JSON field exists", "optional", ""), ("JSON field equals", "id", "3"),
                     ("JSON field equals", "active", "1"), ("JSON field exists", "other", ""),
                     ("JSON field equals", "name", '"Ira"'),
                 )]
        self.assertEqual([row["passed"] for row in evaluate(rules, self.response)], [True, True, False, False, True])
        self.assertIsNone(json_field({"a": [None]}, "a.0"))

    def test_body_and_size_assertions(self):
        rules = [{"kind": kind, "path": "", "expected": value} for kind, value in (
            ("Contains text", "Ira"), ("Omits text", "Mira"), ("Minimum size (bytes)", "10"),
            ("Maximum size (bytes)", "10"),
        )]
        self.assertEqual([row["passed"] for row in evaluate(rules, self.response)], [True, True, True, False])


class AnalyticsTests(unittest.TestCase):
    def test_numpy_statistics_include_http_errors_and_exclude_transport_errors(self):
        metrics = summarize([
            {"status": 200, "latency_ms": 20, "outcome": "Success"},
            {"status": 500, "latency_ms": 40, "outcome": "HTTP error"},
            {"status": None, "latency_ms": 500, "outcome": "Network failure"},
        ], requested=4, wall_seconds=2)
        for key, value in {"median": 30, "std": 10, "p95": 39, "completed": 3, "http_errors": 1,
                           "network_errors": 1, "throughput": 1.5, "minimum": 20, "maximum": 40}.items():
            self.assertAlmostEqual(metrics[key], value)

    def test_empty_statistics_and_search(self):
        self.assertIsNone(summarize([], 5, 0)["mean"])
        frame = filter_history(history_frame([]), search="health", status="2xx")
        self.assertEqual(history_summary(frame)["Total requests"], 0)

    def test_history_filter_and_summary(self):
        frame = history_frame([
            {"id": "1", "timestamp": "2025-08-02T10:00:00Z", "method": "GET", "url": "http://localhost/students",
             "status": 200, "elapsed_ms": 12, "size": 200, "outcome": "Success"},
            {"id": "2", "timestamp": "2025-08-03T10:00:00Z", "method": "POST", "url": "http://localhost/students",
             "status": 500, "elapsed_ms": 40, "size": 40, "outcome": "HTTP error"},
        ])
        picked = filter_history(frame, method="GET", endpoint="students", start="2025-08-02",
                                end="2025-08-02", category="2xx", search="localhost")
        self.assertEqual(picked["id"].tolist(), ["1"])
        self.assertEqual(history_summary(picked)["Average latency"], 12)
        self.assertEqual(history_summary(frame)["Unique endpoints"], 1)
