"""Exercise the Windows desktop entry points with isolated application data."""

from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from api_probe.analytics import CHARTS
from api_probe.storage import DEFAULTS, Store
from api_probe.ui.main import MainWindow


class DesktopTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = root = tk.Tk()
        except tk.TclError:
            self.skipTest("A display is required for Tkinter.")
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = MainWindow(root, Store(self.directory.name))
        self.errors = []
        self.root.report_callback_exception = lambda error_type, error, tb: self.errors.append(error)
        self.addCleanup(self.close)
        self.root.geometry("1010x690")
        self.root.update()

    def close(self):
        if not self.app.closed:
            self.app.close()
            deadline = time.monotonic() + 3
            while not self.app.closed and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)
        self.assertTrue(self.app.closed)
        self.assertIsNone(self.app.server.port)

    def wait_until(self, predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if self.errors:
                raise self.errors[0]
            if predicate():
                return
            time.sleep(0.01)
        self.fail(f"Timed out waiting for GUI. Last status: {self.app.status.get()}")

    def test_guided_scenarios_and_exports(self):
        app = self.app
        app.start_server(0)
        self.wait_until(lambda: app.server.port and not app.server_busy)
        for index in range(8):
            with self.subTest(scenario=index + 1):
                target = Path(self.directory.name) / "guided-history.csv"
                with patch("tkinter.filedialog.asksaveasfilename", return_value=target):
                    app.navigation["Guided Demo"].invoke()
                    app.run_scenario(index)
                    if index == 3:
                        self.wait_until(lambda: "request" in app.jobs.active)
                        app.navigation["Demo Server"].invoke()
                        self.assertEqual(app.current, "Demo Server")
                    self.wait_until(lambda: not app.walkthrough.active)
                    if index == 0:
                        self.assertIn("2 passed", app.response.test_summary.cget("text"))
                    if index == 1:
                        self.assertIn("Ira Mehta", app.response.contents["Pretty"])
                        self.assertEqual(app.store.history[1]["status"], 201)
                    if index == 2:
                        self.assertEqual([row["status"] for row in app.store.history[:5]], [500, 404, None, None, None])
                    if index == 4:
                        self.assertGreater(app.report["speedup"], 1)
                        self.assertGreaterEqual(app.benchmark.table.winfo_height(), 90)
                        for extension in ("csv", "json"):
                            exported = Path(self.directory.name) / f"trial.{extension}"
                            with patch("tkinter.filedialog.asksaveasfilename", return_value=exported):
                                app.benchmark.export(extension)
                            self.assertTrue(exported.stat().st_size)
                    if index == 5:
                        self.wait_until(lambda: bool(app.response.hits))
                    if index == 7:
                        self.wait_until(target.is_file)
                        self.assertIn("http", target.read_text(encoding="utf-8-sig"))
        self.assertTrue(Store(self.directory.name).history)
        app.show("Analytics")
        for chart in CHARTS:
            app.analytics.chart.set(chart)
            app.analytics.refresh()
            self.root.update()
            self.assertTrue(app.analytics.figure.axes)
        chart_file = Path(self.directory.name) / "analysis.png"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=chart_file):
            app.analytics.export("chart")
        self.assertEqual(chart_file.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        app.apply_settings(DEFAULTS | {"theme": "Light"})
        self.assertEqual(Store(self.directory.name).settings["theme"], "Light")
        self.assertFalse(self.errors)
