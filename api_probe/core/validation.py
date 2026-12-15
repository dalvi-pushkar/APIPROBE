"""Validate request input before it reaches the transport layer."""

import json
from math import isfinite
import re
from urllib.parse import urlsplit

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
BODY_TYPES = ("None", "JSON", "Text", "Form")
AUTH_TYPES = ("None", "Basic", "Bearer")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}")
VARIABLE_NAME = re.compile(r"[A-Za-z_][\w.-]*")
HEADER_NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")


class ProbeError(Exception):
    """An operation failed with a message suitable for display."""


class InputError(ProbeError):
    """User-supplied input could not be used."""


class NetworkError(ProbeError):
    """The HTTP client could not obtain a complete response."""

    def __init__(self, kind, message, elapsed_ms=0.0):
        super().__init__(message)
        self.kind = kind
        self.elapsed_ms = elapsed_ms


class Cancelled(ProbeError):
    """The operation was cancelled at a cooperative checkpoint."""


def resolve(value, variables):
    def substitute(match):
        key = match.group(1)
        if key not in variables:
            raise InputError(f"Undefined environment variable: {key}")
        return variables[key]

    return VARIABLE.sub(substitute, value)


def validate_url(url):
    if not url:
        raise InputError("Enter a request URL.")
    if re.search(r"[\s\x00-\x1f\x7f]", url) or "\\" in url:
        raise InputError("Encode spaces and remove invalid characters from the URL.")
    try:
        parts = urlsplit(url)
        port = parts.port
        hostname = parts.hostname
    except ValueError as error:
        raise InputError("The URL has an invalid host or port.") from error
    if parts.scheme.lower() not in {"http", "https"}:
        raise InputError("Use an http:// or https:// URL.")
    if not hostname:
        raise InputError("The URL must include a host.")
    if parts.username is not None or parts.password is not None:
        raise InputError("Use the Auth tab for credentials.")
    if port == 0 or parts.netloc.endswith(":"):
        raise InputError("Enter a valid port number.")
    return parts


def parse_json(text):
    def invalid_constant(_):
        raise ValueError("JSON numbers must be finite.")

    def finite_float(value):
        number = float(value)
        return number if isfinite(number) else invalid_constant(value)

    try:
        return json.loads(text, parse_constant=invalid_constant, parse_float=finite_float)
    except json.JSONDecodeError as error:
        raise InputError(f"JSON line {error.lineno}, column {error.colno}: {error.msg}.") from error
    except (ValueError, RecursionError) as error:
        raise InputError("JSON contains an unsupported number or nesting depth.") from error


def bounded(value, minimum, maximum, label, cast=int):
    try:
        number = cast(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise InputError(f"{label} must be a valid number.") from error
    if isinstance(value, bool) or (cast is int and isinstance(value, float) and value != number):
        raise InputError(f"{label} must be a whole number.")
    if not minimum <= number <= maximum:
        raise InputError(f"{label} must be from {minimum} to {maximum}.")
    return number
