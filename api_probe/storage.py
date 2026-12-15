"""JSON-backed settings, environments, history and collections."""

import json
import logging
import os
import re
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .core.assertions import TYPES
from .core.http import collection_config, history_config, redact_secrets, request_config, safe_url
from .core.validation import AUTH_TYPES, BODY_TYPES, METHODS, VARIABLE_NAME, InputError, ProbeError, bounded

LOGGER = logging.getLogger(__name__)
MAX_REQUESTS = 120
MAX_WORKERS = 12
JSON_LIMIT = 16 * 1024 * 1024
DEFAULTS = {
    "theme": "Dark", "timeout": 10.0, "method": "GET", "history_limit": 500,
    "port": 8080, "benchmark_count": 18, "benchmark_workers": 6,
}


class StorageError(ProbeError):
    """A local data or export operation failed."""


def ident():
    return uuid4().hex


def write_json(path, value):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, prefix=f".{path.name}.",
        ) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            if stream.tell() > JSON_LIMIT:
                LOGGER.warning("JSON size limit reached for %s", path.name)
                raise StorageError(f"{path.name} exceeds the 16 MiB JSON limit.")
            os.fsync(stream.fileno())
        temporary.replace(path)
    except (OSError, ValueError, TypeError) as error:
        LOGGER.error("Writing %s failed (%s)", path.name, type(error).__name__)
        raise StorageError(f"Could not write {path.name}. Check folder access and free space.") from error
    finally:
        if temporary:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                LOGGER.warning("Could not clean up a temporary file.")


def read_json(path, maximum=JSON_LIMIT):
    path = Path(path)
    try:
        with path.open(encoding="utf-8-sig") as stream:
            content = stream.read(maximum + 1)
        if len(content) > maximum:
            raise ValueError("JSON exceeds the file size limit.")
        return json.loads(content)
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        LOGGER.warning("Reading %s failed (%s)", path.name, type(error).__name__)
        raise StorageError(f"Could not read {path.name}. Check access and JSON format.") from error


def validate_settings(values):
    settings = DEFAULTS | values
    if settings["theme"] not in ("Dark", "Light") or settings["method"] not in METHODS:
        raise InputError("Select a valid theme and HTTP method.")
    return {
        "theme": settings["theme"], "method": settings["method"],
        "timeout": bounded(settings["timeout"], 0.1, 120, "Default timeout", float),
        "history_limit": bounded(settings["history_limit"], 10, 5000, "History limit"),
        "port": bounded(settings["port"], 1024, 65535, "Demo server port"),
        "benchmark_count": bounded(settings["benchmark_count"], 1, MAX_REQUESTS, "Benchmark request count"),
        "benchmark_workers": bounded(settings["benchmark_workers"], 1, MAX_WORKERS, "Benchmark worker count"),
    }


def _validate_rows(rows):
    if not isinstance(rows, list) or len(rows) > 200 or any(
        not isinstance(row, dict) or not isinstance(row.get("key"), str)
        or not isinstance(row.get("value"), str) or type(row.get("enabled")) is not bool for row in rows
    ):
        raise InputError("A request has invalid header or parameter rows.")
    return [{key: row[key] for key in ("key", "value", "enabled")} for row in rows]


def validate_config(value):
    if not isinstance(value, dict):
        raise InputError("A saved request must contain a request configuration.")
    defaults = request_config()
    config = {key: value.get(key, fallback) for key, fallback in defaults.items()}
    if (config["method"] not in METHODS or config["body_type"] not in BODY_TYPES
            or config["auth_type"] not in AUTH_TYPES or type(config["redirects"]) is not bool):
        raise InputError("A saved request has an invalid method, body, authentication or redirect setting.")
    for key in ("url", "body", "username", "password", "token"):
        if not isinstance(config[key], str):
            raise InputError(f"A saved request has an invalid {key} value.")
    config["timeout"] = bounded(config["timeout"], 0.1, 120, "Timeout", float)
    for field in ("params", "headers"):
        config[field] = _validate_rows(config[field])
    rules = config["assertions"]
    if not isinstance(rules, list) or len(rules) > 30 or any(
        not isinstance(rule, dict) or rule.get("kind") not in TYPES or
        not all(isinstance(rule.get(key), str) for key in ("path", "expected")) for rule in rules
    ):
        raise InputError("A saved request contains invalid assertions.")
    config["assertions"] = [{key: rule[key] for key in ("kind", "path", "expected")} for rule in rules]
    return config


def demo_collection():
    data = [
        ("Get All Students", "GET", "/students", ""),
        ("Get Student by ID", "GET", "/students/1", ""),
        ("Create Student", "POST", "/students", '{"name": "Ira Mehta", "course": "MCA", "year": 1}'),
        ("Replace Student", "PUT", "/students/1", '{"name": "Aarav Shah", "course": "MCA", "year": 2}'),
        ("Update Student", "PATCH", "/students/1", '{"year": 2}'),
        ("Delete Student", "DELETE", "/students/1", ""),
        ("Health Check", "GET", "/health", ""),
        ("Slow Response", "GET", "/slow?delay=0.2", ""),
        ("Server Error", "GET", "/error", ""),
        ("Not Found", "GET", "/notfound", ""),
        ("Large Response", "GET", "/large", ""),
        ("Request Headers", "GET", "/headers", ""),
        ("Redirect", "GET", "/redirect", ""),
        ("Echo", "POST", "/echo", '{"message": "Hello from APIProbe"}'),
    ]
    return {"id": "local-demo", "name": "Demo Student API", "requests": [
        {"id": ident(), "name": name, "config": request_config(
            method, "{{demo_url}}" + path, body_type="JSON" if body else "None", body=body,
            assertions=[{"kind": "Status code", "path": "", "expected": "200"}] if path == "/health" else [],
        )}
        for name, method, path, body in data
    ]}


def validated_collections(value, *, imported=False):
    if not isinstance(value, list) or len(value) > 300:
        raise InputError("Collections must be an array of at most 300 collections.")
    clean = []
    used_ids = set()

    def item_id(item):
        if imported:
            return ident()
        item_key = item.get("id")
        if (not isinstance(item_key, str) or not re.fullmatch(r"[\w-]{1,64}", item_key)
                or item_key in used_ids):
            raise InputError("A collection or request has an invalid or duplicate ID.")
        used_ids.add(item_key)
        return item_key

    for collection in value:
        if not isinstance(collection, dict) or not isinstance(collection.get("name"), str):
            raise InputError("Every collection needs a name.")
        name = collection["name"].strip()
        rows = collection.get("requests")
        if not name or len(name) > 100 or not isinstance(rows, list) or len(rows) > 400:
            raise InputError("A collection has an invalid name or too many requests.")
        entry = {"id": item_id(collection), "name": name, "requests": []}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                raise InputError("Every saved request needs a name.")
            if not row["name"].strip() or len(row["name"]) > 100:
                raise InputError("A request name must contain 1–100 characters.")
            entry["requests"].append({
                "id": item_id(row), "name": row["name"].strip(),
                "config": collection_config(validate_config(row.get("config"))),
            })
        clean.append(entry)
    return clean


def validated_environments(value):
    if not isinstance(value, dict) or not isinstance(value.get("items"), list):
        raise InputError("Invalid environment data.")
    environment_ids = set()
    for environment in value["items"]:
        if not isinstance(environment, dict):
            raise InputError("Invalid environment.")
        env_id, name, variables = (environment.get(key) for key in ("id", "name", "variables"))
        if not isinstance(env_id, str) or env_id in environment_ids or not isinstance(name, str):
            raise InputError("Invalid environment identity.")
        if not isinstance(variables, dict) or any(
            not VARIABLE_NAME.fullmatch(key) or not isinstance(item, str) for key, item in variables.items()
        ):
            raise InputError("Invalid environment variables.")
        environment_ids.add(env_id)
    if value.get("active") is not None and value["active"] not in environment_ids:
        raise InputError("The active environment does not exist.")
    return value


def validated_history(value):
    if not isinstance(value, list):
        raise InputError("History must contain a list of request records.")
    keys = ("id", "method", "url", "status", "elapsed_ms", "size", "timestamp", "outcome", "config")
    seen = set()
    for row in value:
        if not isinstance(row, dict) or not all(key in row for key in keys):
            raise InputError("History contains an invalid request record.")
        if (not all(isinstance(row[key], str) for key in ("id", "method", "url", "timestamp", "outcome"))
                or row["id"] in seen or row["method"] not in METHODS
                or row["outcome"] not in ("Success", "HTTP error", "Network error", "Invalid input")):
            raise InputError("History contains invalid request metadata.")
        seen.add(row["id"])
        bounded(row["elapsed_ms"], 0, 86_400_000, "Response time", float)
        bounded(row["size"], 0, 4 * 1024 * 1024, "Response size")
        if row["status"] is not None:
            bounded(row["status"], 100, 999, "HTTP status")
        try:
            datetime.fromisoformat(row["timestamp"])
        except ValueError as error:
            raise InputError("History contains an invalid timestamp.") from error
        row["config"] = history_config(validate_config(row["config"]))
        row["url"] = safe_url(row["url"])
    return value


class Store:
    """The GUI thread owns this state. Commits replace files before memory."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.warnings = []
        self.secrets = {}
        self.settings = self._load("settings", DEFAULTS, validate_settings)
        self.history = self._load("history", [], validated_history)
        self.collections = self._load("collections", [demo_collection()], validated_collections)
        self.environments = self._load("environments", {
            "active": "demo", "items": [{"id": "demo", "name": "Local Demo", "variables": {
                "base_url": f"http://127.0.0.1:{self.settings['port']}", "api_version": "v1",
            }}],
        }, validated_environments)

    def _load(self, key, default, validate):
        path = self.directory / f"{key}.json"
        if path.exists():
            try:
                return validate(read_json(path))
            except (ProbeError, TypeError) as error:
                backup = path.with_name(f"{path.name}.damaged-{ident()[:8]}")
                try:
                    path.replace(backup)
                except OSError as failure:
                    LOGGER.error("Could not preserve %s (%s)", key, type(failure).__name__)
                    raise StorageError(f"Could not preserve damaged {path.name}. Check folder access.") from failure
                LOGGER.warning("Restored defaults for %s (%s)", key, type(error).__name__)
                self.warnings.append(f"Recovered {path.name}. Original preserved as {backup.name}.")
        self.commit(key, default)
        return deepcopy(default)

    def commit(self, key, value):
        write_json(self.directory / f"{key}.json", value)
        setattr(self, key, deepcopy(value))

    def variables(self, demo_url):
        active = self.environments["active"]
        selected = next((item for item in self.environments["items"] if item["id"] == active), None)
        public = selected["variables"].copy() if selected else {}
        secrets = self.secrets.get(active, {}).copy()
        if active == "demo":
            public["base_url"] = demo_url
        return public | secrets | {"demo_url": demo_url}

    def secret_values(self):
        return tuple(value for environment in self.secrets.values() for value in environment.values() if value)

    def add_history(self, config, response=None, *, outcome=None, elapsed=0.0, target=None):
        secrets = (*self.secret_values(), config["token"], config["password"])
        safe = history_config(config, secrets)
        url = safe["url"] if target is None else redact_secrets(safe_url(target), secrets)
        if outcome is None:
            outcome = "Success" if response.success else "HTTP error"
        record = {
            "id": ident(), "method": safe["method"], "url": url, "config": safe,
            "status": response.status if response else None,
            "elapsed_ms": response.elapsed_ms if response else elapsed, "size": response.size if response else 0,
            "timestamp": response.timestamp if response else datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "outcome": outcome,
        }
        self.commit("history", [record, *self.history][:self.settings["history_limit"]])

    def export_collection(self, path, collection_id=None):
        values = [item for item in self.collections if collection_id is None or item["id"] == collection_id]
        write_json(path, {"format": "apiprobe-collections", "version": 1,
                          "collections": validated_collections(values)})

    def import_collections(self, path):
        document = read_json(path)
        if (not isinstance(document, dict) or document.get("format") != "apiprobe-collections"
                or document.get("version") != 1):
            raise InputError("Choose an APIProbe version 1 collection export.")
        incoming = validated_collections(document.get("collections"), imported=True)
        merged = validated_collections([*self.collections, *incoming])
        self.commit("collections", merged)
        return len(incoming)
