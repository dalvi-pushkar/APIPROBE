"""Evaluate declarative conditions against a real HTTP response."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from .validation import InputError, bounded, parse_json

TYPES = (
    "Status code", "Maximum time (ms)", "Content type", "Contains text", "Omits text",
    "Matches regex", "JSON field exists", "JSON field equals", "Minimum size (bytes)",
    "Maximum size (bytes)",
)
PATH_PART = re.compile(r"[^.\[\]]+|\[(\d+)\]")
MISSING = object()


def regex_spans(pattern, content, exact_case=True, maximum=1000):
    if len(pattern) > 2000:
        raise InputError("Regular expressions are limited to 2,000 characters.")
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("regex_worker.py"))],
            input=json.dumps([pattern, content, exact_case, maximum]),
            encoding="utf-8", capture_output=True, timeout=2,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired as error:
        raise InputError("The regular expression exceeded its two-second limit.") from error
    except OSError as error:
        raise InputError("The regular expression process could not start.") from error
    if result.returncode:
        raise InputError("The regular expression process could not finish.")
    reply = json.loads(result.stdout)
    if "error" in reply:
        raise InputError(f"Invalid regular expression: {reply['error']}")
    return reply["spans"]


def json_field(document, path):
    """Traverse names, dotted array positions and bracket array positions."""
    if not re.fullmatch(r"(?:[^.\[\]]+|\[\d+\])(?:\.[^.\[\]]+|\[\d+\])*", path):
        raise InputError("Enter a path such as students[0].name.")
    current = document
    for part in PATH_PART.finditer(path):
        key = part.group()
        if isinstance(current, dict) and part.group(1) is None:
            current = current.get(key, MISSING)
        elif isinstance(current, list):
            index = part.group(1) or key
            try:
                current = current[int(index)] if index.isascii() and index.isdecimal() else MISSING
            except (IndexError, ValueError):
                return MISSING
        else:
            return MISSING
        if current is MISSING:
            break
    return current


def expected_json(value):
    try:
        return parse_json(value)
    except InputError:
        return value


def evaluate(rules, response, cancel=None):
    if not rules:
        return []
    text = response.text()
    try:
        content = parse_json(text) if any(rule["kind"].startswith("JSON") for rule in rules) else MISSING
    except InputError:
        content = MISSING
    from .http import check_cancel
    results = []
    for rule in rules:
        check_cancel(cancel)
        results.append(_evaluate_rule(rule, response, text, content))
    return results


def _evaluate_rule(rule, response, text, content):
    kind, path, expected = rule["kind"], rule["path"], rule["expected"]
    try:
        passed, actual = _check(kind, path, expected, response, text, content)
    except InputError as error:
        passed, actual = False, str(error)
    return {
        "kind": kind, "path": path, "expected": expected or ("Exists" if kind.endswith("exists") else ""),
        "actual": actual, "passed": passed,
    }


def _check(kind, path, expected, response, text, content):
    if kind == "Status code":
        return response.status == bounded(expected, 100, 599, kind), str(response.status)
    if kind == "Maximum time (ms)":
        return response.elapsed_ms <= bounded(expected, 0, 3_600_000, kind, float), f"{response.elapsed_ms:.2f}"
    if kind == "Content type":
        return expected.strip().lower() == response.content_type.split(";")[0].strip().lower(), response.content_type
    if kind in {"Minimum size (bytes)", "Maximum size (bytes)"}:
        size = bounded(expected, 0, 100_000_000, kind)
        if response.truncated and size >= response.size:
            raise InputError(f"Only the first {response.size} bytes were captured.")
        return (response.size >= size if kind.startswith("Minimum") else response.size <= size), str(response.size)
    if kind.startswith("JSON"):
        if response.truncated:
            raise InputError("The JSON response was truncated.")
        if content is MISSING:
            raise InputError("The response is not valid JSON.")
        actual = json_field(content, path)
        if actual is MISSING:
            return False, "Missing"
        if kind == "JSON field exists":
            return True, "Present"
        value = expected_json(expected)
        return (type(actual) is type(value) and actual == value), json.dumps(actual, ensure_ascii=True)[:240]
    if kind in {"Contains text", "Omits text", "Matches regex"}:
        if response.binary:
            raise InputError("Text checks require a text response.")
        found = bool(regex_spans(expected, text, maximum=1)) if kind == "Matches regex" else expected in text
        if not found and response.truncated:
            raise InputError("The requested text may be beyond the capture limit.")
        return (not found if kind == "Omits text" else found), "Found" if found else "Absent"
    raise InputError("Select a supported assertion.")
