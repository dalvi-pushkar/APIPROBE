"""Bounded performance trials and NumPy summaries."""

import ipaddress
import logging
from queue import Empty, Queue
from threading import Event, Thread
from time import perf_counter

import numpy as np

from api_probe.storage import MAX_REQUESTS, MAX_WORKERS
from .http import execute_prepared, prepare, safe_url
from .validation import Cancelled, InputError, NetworkError, SAFE_METHODS, bounded, validate_url

LOGGER = logging.getLogger(__name__)
MODES = ("Sequential", "Concurrent", "Comparison")
METRICS = (
    ("Wall time (s)", "wall_seconds"), ("Requests / second", "throughput"),
    ("Mean (ms)", "mean"), ("P95 (ms)", "p95"),
    ("Requested", "requested"), ("Completed", "completed"), ("Successful", "success"),
    ("HTTP errors", "http_errors"), ("Network failures", "network_errors"),
    ("Success rate (%)", "success_pct"), ("Failure rate (%)", "failure_pct"),
    ("Minimum (ms)", "minimum"), ("Maximum (ms)", "maximum"),
    ("Median (ms)", "median"), ("Std. deviation (ms)", "std"), ("P90 (ms)", "p90"),
    ("P99 (ms)", "p99"),
)
LATENCIES = ("minimum", "maximum", "mean", "median", "std", "p90", "p95", "p99")


def is_local(url):
    host = validate_url(url).hostname
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def summarize(samples, requested, wall_seconds):
    completed = len(samples)
    latencies = np.asarray([row["latency_ms"] for row in samples if row["status"] is not None], dtype=float)
    success = sum(row["outcome"] == "Success" for row in samples)
    http_errors = sum(row["outcome"] == "HTTP error" for row in samples)
    metrics = {
        "requested": requested, "completed": completed, "success": success, "http_errors": http_errors,
        "network_errors": completed - success - http_errors,
        "success_pct": success * 100 / completed if completed else None,
        "failure_pct": (completed - success) * 100 / completed if completed else None,
        "wall_seconds": wall_seconds, "throughput": completed / wall_seconds if wall_seconds > 0 else 0.0,
    }
    values = (
        np.min(latencies), np.max(latencies), np.mean(latencies), np.median(latencies),
        np.std(latencies), *np.percentile(latencies, (90, 95, 99)),
    ) if latencies.size else (None,) * len(LATENCIES)
    metrics.update(zip(LATENCIES, (float(value) if value is not None else None for value in values)))
    return metrics


def prepare_benchmark(config, variables, count, workers, mode):
    if config["method"] not in SAFE_METHODS or mode not in MODES:
        raise InputError("Choose a read-only method and a valid execution mode.")
    count = bounded(count, 1, MAX_REQUESTS, "Request count")
    workers = bounded(workers, 1, MAX_WORKERS, "Worker threads")
    timeout = bounded(config["timeout"], 0.1, 30, "Benchmark timeout", float)
    prepared = prepare(config | {"redirects": False, "timeout": timeout}, variables)
    return prepared, count, workers, mode


def _sample(index, prepared, stop, started):
    try:
        response = execute_prepared(prepared, stop)
        status, latency = response.status, response.elapsed_ms
        outcome = "Success" if response.success else "HTTP error"
        failure = None
    except NetworkError as error:
        status, latency, outcome, failure = None, error.elapsed_ms, "Network failure", error.kind
    return {"index": index, "status": status, "latency_ms": latency, "outcome": outcome,
            "failure": failure, "finished_s": perf_counter() - started}


def _phase(name, prepared, count, workers, stop, progress):
    pending, messages = Queue(), Queue()
    for index in range(1, count + 1):
        pending.put(index)
    started = perf_counter()

    def work():
        try:
            while not stop.is_set():
                try:
                    index = pending.get_nowait()
                except Empty:
                    return
                try:
                    messages.put(("sample", _sample(index, prepared, stop, started)))
                except Cancelled:
                    return
        except Exception as error:
            stop.set()
            messages.put(("error", error))
        finally:
            messages.put(("done", None))

    pool = [Thread(target=work, name=f"{name} HTTP {index + 1}", daemon=True)
            for index in range(workers)]
    for thread in pool:
        thread.start()
    rows, finished, failure = [], 0, None
    while finished < len(pool):
        event, value = messages.get()
        if event == "done":
            finished += 1
        elif event == "error":
            failure = value
        else:
            rows.append(value)
            progress(name, len(rows), sum(row["outcome"] != "Success" for row in rows), perf_counter() - started)
    for thread in pool:
        thread.join()
    if failure is not None:
        raise failure
    wall = perf_counter() - started
    rows.sort(key=lambda row: row["index"])
    return {"name": name, "workers": workers, "samples": rows, "metrics": summarize(rows, count, wall)}


def run_benchmark(prepared, count, workers, mode, stop=None, progress=None, *, target_label=None):
    """Run sequential then concurrent trials when comparison is requested."""
    stop = Event() if stop is None else stop
    progress = progress or (lambda *args: None)
    runs = []
    LOGGER.info("Benchmark started (%s, %d requests per trial, %d configured workers)", mode, count, workers)
    try:
        for trial in ("Sequential", "Concurrent") if mode == "Comparison" else (mode,):
            if stop.is_set():
                break
            progress(trial, 0, 0, 0.0)
            parallelism = 1 if trial == "Sequential" else min(count, workers)
            runs.append(_phase(trial, prepared, count, parallelism, stop, progress))
        speedup = None
        if len(runs) == 2 and not stop.is_set() and all(
            run["metrics"]["completed"] == count for run in runs
        ) and runs[1]["metrics"]["wall_seconds"] > 0:
            speedup = runs[0]["metrics"]["wall_seconds"] / runs[1]["metrics"]["wall_seconds"]
        return {"mode": mode, "target": safe_url(prepared[1]) if target_label is None else target_label,
                "method": prepared[0], "runs": runs,
                "speedup": speedup, "cancelled": stop.is_set()}
    finally:
        LOGGER.info("Benchmark ended (cancelled=%s, trials=%d)", stop.is_set(), len(runs))
