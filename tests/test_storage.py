"""Persistence, corruption recovery, and credential stripping."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from api_probe.core.http import request_config
from api_probe.core.validation import InputError
from api_probe.storage import DEFAULTS, Store, ident, validate_settings, write_json


class StoreTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.directory = Path(workspace.name)
        self.store = Store(self.directory)

    def test_missing_files_are_initialized(self):
        self.assertEqual({path.name for path in self.directory.glob("*.json")},
                         {"settings.json", "history.json", "environments.json", "collections.json"})
        self.assertEqual(self.store.history, [])
        self.assertEqual(self.store.collections[0]["name"], "Demo Student API")

    def test_settings_persist_and_validate(self):
        up = validate_settings({"theme": "Light", "timeout": "3.25", "benchmark_workers": "4"})
        self.store.commit("settings", up)
        self.assertEqual(Store(self.directory).settings, up)
        with self.assertRaises(InputError):
            validate_settings({"history_limit": 0})
        with self.assertRaises(InputError):
            validate_settings({"timeout": float("nan")})

    def test_history_omits_credentials_query_and_payload(self):
        config = request_config("POST", "http://localhost/health?foo=secret-value", body_type="JSON",
                                body='{"password":"never-save"}', auth_type="Bearer", token="never-save",
                                headers=[{"key": "Authorization", "value": "Bearer never-save", "enabled": True},
                                         {"key": "Cookie", "value": "never-save", "enabled": True},
                                         {"key": "Accept", "value": "application/json", "enabled": True}])
        self.store.add_history(config, outcome="Network error")
        text = (self.directory / "history.json").read_text(encoding="utf8")
        self.assertNotIn("never-save", text)
        self.assertNotIn("secret-value", text)
        loaded = Store(self.directory).history[0]
        self.assertEqual(loaded["url"], "http://localhost/health")
        self.assertEqual(loaded["config"]["headers"][0]["key"], "Accept")
        self.assertEqual(loaded["outcome"], "Network error")

    def test_collection_import_export_and_assertion_round_trip(self):
        original = deepcopy(self.store.collections)
        original[0]["requests"].append({"id": ident(), "name": "Protected", "config": request_config(
            url="http://localhost/path?api_key=secret-value&sort=asc", token="abc-secret", auth_type="Bearer",
            headers=[{"key": "Authorization", "value": "{{auth_header}}", "enabled": True}],
            assertions=[{"kind": "Status code", "path": "", "expected": "200"}],
        )})
        self.store.commit("collections", original)
        loaded = Store(self.directory)
        exported = self.directory / "export.json"
        loaded.export_collection(exported)
        text = exported.read_text(encoding="utf8")
        self.assertNotIn("abc-secret", text)
        self.assertNotIn("secret-value", text)
        self.assertIn("{{auth_header}}", text)
        self.assertEqual(loaded.import_collections(exported), 1)
        request = loaded.collections[-1]["requests"][-1]["config"]
        self.assertEqual(request["params"], [{"key": "sort", "value": "asc", "enabled": True}])
        self.assertEqual(request["assertions"][0]["expected"], "200")
        self.assertNotEqual(loaded.collections[0]["id"], loaded.collections[-1]["id"])

    def test_invalid_import_does_not_modify_existing_collections(self):
        exported = self.directory / "broken.json"
        write_json(exported, {"format": "apiprobe-collections", "version": 1, "collections": [{"name": "Missing"}]})
        saved = self.store.collections
        with self.assertRaises(InputError):
            self.store.import_collections(exported)
        self.assertEqual(saved, self.store.collections)

    def test_corrupted_file_is_backed_up_and_replaced(self):
        path = self.directory / "settings.json"
        path.write_text("{!!!", encoding="utf8")
        restored = Store(self.directory)
        self.assertEqual(restored.settings, DEFAULTS)
        self.assertEqual(json.loads(path.read_text(encoding="utf8")), DEFAULTS)
        backup = next(self.directory.glob("settings.json.damaged-*"))
        self.assertEqual(backup.read_text(encoding="utf8"), "{!!!")
        self.assertEqual(len(restored.warnings), 1)

    def test_secret_environment_values_are_memory_only(self):
        self.store.secrets["demo"] = {"secret_var": "in-memory-only"}
        self.assertEqual(self.store.variables("http://localhost")["secret_var"], "in-memory-only")
        self.assertNotIn("secret_var", Store(self.directory).variables("http://localhost"))

    def test_history_tracks_actual_endpoint_without_resolved_secret(self):
        self.store.secrets["demo"] = {"path_secret": "secret value"}
        config = request_config(url="{{base_url}}/student/{{path_secret}}")
        self.store.add_history(config, outcome="Network error",
                               target="http://localhost:3456/student/secret%20value?tag=private")
        row = Store(self.directory).history[0]
        self.assertEqual(row["url"], "http://localhost:3456/student/REDACTED")
        self.assertEqual(row["config"]["url"], config["url"])
