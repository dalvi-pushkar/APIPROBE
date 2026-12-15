"""Synchronous HTTP transport called from background threads or the CLI."""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from urllib.parse import parse_qsl, quote, quote_plus, urljoin, urlsplit, urlunsplit

import requests

from .validation import (
    AUTH_TYPES, BODY_TYPES, HEADER_NAME, METHODS, VARIABLE, Cancelled, InputError, NetworkError,
    bounded, parse_json, resolve, validate_url,
)

LOGGER = logging.getLogger(__name__)
MAX_RESPONSE = 4 * 1024 * 1024
VIEW_LIMIT = 256 * 1024
SENSITIVE = re.compile(
    r"auth|(?:^|[-_])sid(?:$|[-_])|bearer|cookie|csrf|key|pass|session|secret|token|signature|credential",
    re.I,
)


def request_config(method="GET", url="", timeout=10, **options):
    """Return independent, JSON-compatible defaults for one request."""
    return {
        "method": method, "url": url, "timeout": timeout, "redirects": True,
        "params": [], "headers": [], "body_type": "None", "body": "",
        "auth_type": "None", "username": "", "password": "", "token": "",
        "assertions": [], **options,
    }


def safe_url(url):
    """Drop query values, user credentials and fragments from persisted URLs."""
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", ""))
    except ValueError:
        return ""


def redact_secrets(text, secrets):
    variants = {encoded for secret in secrets if secret
                for encoded in (secret, quote(secret, safe="", errors="surrogatepass"),
                                quote_plus(secret, safe="", errors="surrogatepass"))}
    if not variants:
        return text
    pattern = "|".join(re.escape(value) for value in sorted(variants, key=len, reverse=True))
    return re.sub(pattern, "REDACTED", text)


def history_config(config, secret_values=()):
    """Retain a restorable template with body and credential material omitted."""
    safe = request_config(config["method"], safe_url(config["url"]), config["timeout"],
                          redirects=config["redirects"])
    secrets = tuple(value for value in (*secret_values, config["token"], config["password"]) if value)
    if redact_secrets(safe["url"], secrets) != safe["url"]:
        safe["url"] = ""
    for field in ("params", "headers"):
        safe[field] = [
            row.copy() for row in config[field]
            if not SENSITIVE.search(row["key"])
            and not VARIABLE.search(row["key"])
            and redact_secrets(row["key"], secrets) == row["key"]
            and redact_secrets(row["value"], secrets) == row["value"]
        ]
    return safe


def collection_config(config):
    """Keep request structure and placeholders while omitting literal credentials."""
    safe = {**config, "url": safe_url(config["url"]), "username": "", "password": "", "token": ""}
    for field in ("username", "password", "token"):
        if VARIABLE.fullmatch(config[field]):
            safe[field] = config[field]
    try:
        query = urlsplit(config["url"]).query
        query_rows = [
            {"key": key, "value": value, "enabled": True}
            for key, value in parse_qsl(query, keep_blank_values=True)
        ]
    except ValueError:
        query_rows = []
    for field in ("params", "headers"):
        rows = query_rows + config[field] if field == "params" else config[field]
        safe[field] = [
            row.copy() for row in rows
            if (not SENSITIVE.search(row["key"]) and not VARIABLE.search(row["key"]))
            or VARIABLE.fullmatch(row["value"])
            or (row["value"].startswith(("Bearer ", "Basic ")) and VARIABLE.fullmatch(row["value"].split(" ", 1)[1]))
        ]
    return safe


def prepare(config, variables):
    method = config["method"].upper()
    if method not in METHODS:
        raise InputError("Select a supported HTTP method.")
    url = resolve(config["url"].strip(), variables)
    validate_url(url)
    timeout = bounded(config["timeout"], 0.1, 120, "Timeout", float)
    params = [
        (resolve(row["key"], variables), resolve(row["value"], variables))
        for row in config["params"] if row["enabled"] and row["key"]
    ]
    headers = {}
    for row in config["headers"]:
        if not row["enabled"]:
            continue
        name = resolve(row["key"], variables)
        value = resolve(row["value"], variables)
        if not HEADER_NAME.fullmatch(name):
            raise InputError("An enabled header has an invalid name.")
        if name.lower() in {"content-length", "transfer-encoding"}:
            raise InputError("The HTTP client calculates message framing automatically.")
        try:
            value.encode("latin-1")
        except UnicodeEncodeError as error:
            raise InputError("HTTP header values must use Latin-1 characters.") from error
        if value != value.lstrip() or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", value):
            raise InputError("A header has invalid whitespace or control characters.")
        headers[name] = value

    auth_type = config["auth_type"]
    if auth_type not in AUTH_TYPES:
        raise InputError("Select a supported authentication method.")
    auth = None
    if auth_type == "Basic":
        username = resolve(config["username"], variables)
        password = resolve(config["password"], variables)
        if ":" in username:
            raise InputError("A Basic authentication username cannot contain a colon.")
        try:
            username.encode("latin-1")
            password.encode("latin-1")
        except UnicodeEncodeError as error:
            raise InputError("Basic authentication credentials must use Latin-1 characters.") from error
        auth = (username, password)
    elif auth_type == "Bearer":
        token = resolve(config["token"], variables)
        if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise InputError("Enter a valid Bearer token.")
        headers = {key: value for key, value in headers.items() if key.lower() != "authorization"}
        headers["Authorization"] = f"Bearer {token}"

    body_type = config["body_type"]
    if body_type not in BODY_TYPES:
        raise InputError("Select a supported request body type.")
    data = None
    if body_type != "None":
        body = resolve(config["body"], variables)
        try:
            payload = body.encode("utf-8")
        except UnicodeEncodeError as error:
            raise InputError("The request body contains invalid Unicode.") from error
        if len(payload) > MAX_RESPONSE:
            raise InputError("Request bodies are limited to 4 MiB.")
        if body_type == "JSON":
            parse_json(body)
        if body_type == "Form":
            try:
                data = parse_qsl(body, keep_blank_values=True, max_num_fields=500, strict_parsing=True)
            except ValueError as error:
                raise InputError("Enter URL-encoded key=value form fields (up to 500).") from error
        else:
            data = payload
        if not any(key.lower() == "content-type" for key in headers):
            headers["Content-Type"] = {
                "JSON": "application/json", "Text": "text/plain; charset=utf-8",
                "Form": "application/x-www-form-urlencoded",
            }[body_type]
    return method, url, {
        "params": params, "headers": headers, "data": data, "auth": auth,
        "timeout": timeout, "follow": config["redirects"],
    }


@dataclass
class Response:
    status: int
    reason: str
    elapsed_ms: float
    body: bytes
    size: int
    content_type: str
    encoding: str
    url: str
    timestamp: str
    headers: dict
    redirects: tuple
    request: dict
    truncated: bool

    @property
    def success(self):
        return 200 <= self.status < 400

    @property
    def binary(self):
        mime = self.content_type.split(";")[0].lower()
        textual = mime.startswith("text/") or any(
            marker in mime for marker in ("json", "xml", "javascript", "x-www-form-urlencoded")
        )
        if textual:
            return False
        if mime and mime != "application/octet-stream":
            return True
        sample = self.body[:2048]
        try:
            sample.decode("utf-8", errors="strict")
        except UnicodeError:
            return bool(sample)
        return b"\x00" in sample

    def text(self, limit=None):
        if self.binary:
            return ""
        try:
            return self.body[:limit].decode(self.encoding, errors="replace")
        except (LookupError, UnicodeError):
            return self.body[:limit].decode("utf-8", errors="replace")


def _transport_error(error, elapsed):
    exceptions = requests.exceptions
    chain = error
    seen = set()
    while chain and id(chain) not in seen:
        seen.add(id(chain))
        name = type(chain).__name__
        if isinstance(chain, exceptions.SSLError) or name in {"SSLError", "SSLCertVerificationError"}:
            return NetworkError("tls", "TLS verification failed. Check the server certificate.", elapsed)
        if isinstance(chain, exceptions.Timeout) or name in {"ReadTimeoutError", "ConnectTimeoutError"}:
            return NetworkError("timeout", "The request timed out. Check the endpoint or timeout.", elapsed)
        if name in {"NameResolutionError", "gaierror"}:
            return NetworkError("dns", "The server name could not be resolved.", elapsed)
        child = chain.__cause__ or chain.__context__
        if not child:
            child = next((part for part in chain.args if isinstance(part, Exception)), None)
        chain = child if child is not chain else None
    if isinstance(error, exceptions.TooManyRedirects):
        return NetworkError("redirect", "The server exceeded the redirect limit.", elapsed)
    if isinstance(error, (exceptions.InvalidURL, exceptions.InvalidHeader)):
        return NetworkError("invalid", "The HTTP client rejected the URL or headers.", elapsed)
    return NetworkError("connection", "The HTTP connection failed. Check the server and address.", elapsed)


class _StreamingSession(requests.Session):
    def get_redirect_target(self, response):
        # Suppress Requests' eager reads of redirect bodies, even for allow_redirects=False.
        return None


def _origin(parts):
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def _next_request(response, method, options, elapsed):
    target = urljoin(response.url, response.headers["Location"])
    try:
        same_origin = _origin(validate_url(response.url)) == _origin(validate_url(target))
    except InputError as error:
        raise NetworkError("redirect", "The server returned an invalid redirect URL.", elapsed) from error
    headers = options["headers"]
    options = {**options, "params": None, "headers": {key: value for key, value in headers.items()
                                                    if key.lower() != "cookie"}}
    if not same_origin:
        options["auth"] = None
        options["headers"] = {key: value for key, value in options["headers"].items()
                              if not SENSITIVE.search(key) and key.lower() != "host"}
    status = response.status_code
    if (status in (302, 303) and method != "HEAD") or (status == 301 and method == "POST"):
        method = "GET"
    if status not in (307, 308):
        options["data"] = None
        options["headers"] = {key: value for key, value in options["headers"].items()
                              if key.lower() != "content-type"}
    return method, target, options


def _read_body(response, cancel, started, timeout):
    body = bytearray()
    for chunk in response.iter_content(65536):
        check_cancel(cancel)
        _check_timeout(started, timeout)
        space = MAX_RESPONSE - len(body)
        body.extend(chunk[:space])
        if len(chunk) > space:
            return bytes(body), True
    return bytes(body), False


def _check_timeout(started, timeout):
    elapsed = perf_counter() - started
    if elapsed >= timeout:
        raise NetworkError("timeout", "The response exceeded the request timeout.", elapsed * 1000)
    return timeout - elapsed


def _make_response(response, body, truncated, elapsed, redirects):
    LOGGER.info("Request %s returned HTTP %d in %.1f ms", response.request.method, response.status_code, elapsed)
    return Response(
        response.status_code, response.reason or "", elapsed, body, len(body),
        response.headers.get("Content-Type", ""), response.encoding or "utf-8",
        response.url, datetime.now(timezone.utc).isoformat(timespec="milliseconds"), dict(response.headers),
        tuple(redirects),
        {
            "method": response.request.method, "url": safe_url(response.request.url),
            "headers": {key: "<redacted>" if SENSITIVE.search(key) else value
                        for key, value in response.request.headers.items()},
        }, truncated,
    )


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("Cancelled.")


def execute(config, variables=None, cancel=None):
    return execute_prepared(prepare(config, variables or {}), cancel)


def execute_prepared(prepared, cancel=None):
    method, url, options = prepared
    check_cancel(cancel)
    started = perf_counter()
    follow, timeout = options["follow"], options["timeout"]
    options = {key: value for key, value in options.items() if key not in {"follow", "timeout"}}
    redirects = []
    try:
        with _StreamingSession() as session:
            session.trust_env = False
            while True:
                remaining = _check_timeout(started, timeout)
                with session.request(method, url, **options, timeout=remaining, stream=True,
                                     allow_redirects=False) as response:
                    check_cancel(cancel)
                    if follow and response.is_redirect:
                        elapsed = (perf_counter() - started) * 1000
                        if len(redirects) == 8:
                            raise NetworkError("redirect", "The server exceeded the redirect limit.", elapsed)
                        redirects.append((response.status_code, safe_url(response.url)))
                        method, url, options = _next_request(response, method, options, elapsed)
                        continue
                    body, truncated = _read_body(response, cancel, started, timeout)
                    check_cancel(cancel)
                    _check_timeout(started, timeout)
                    return _make_response(response, body, truncated, (perf_counter() - started) * 1000, redirects)
    except requests.RequestException as error:
        check_cancel(cancel)
        failure = _transport_error(error, (perf_counter() - started) * 1000)
        LOGGER.info("Request %s failed (%s, %s)", method, failure.kind, type(error).__name__)
        raise failure from error
