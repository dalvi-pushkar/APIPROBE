"""Pandas reports and Matplotlib plots based on measured application data."""

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .storage import StorageError

LOGGER = logging.getLogger(__name__)
HISTORY_COLUMNS = ("id", "timestamp", "method", "url", "status", "elapsed_ms", "size", "outcome")
CATEGORIES = ("All outcomes", "2xx", "3xx", "4xx", "5xx", "Network error", "Invalid input")
CHARTS = (
    "Response time trend", "HTTP status distribution", "Success vs failure", "HTTP method distribution",
    "Average latency by endpoint", "Sequential vs concurrent", "Benchmark latency distribution",
)


def history_frame(records):
    frame = pd.DataFrame.from_records(records, columns=HISTORY_COLUMNS)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce", utc=True)
    frame["status"] = pd.to_numeric(frame["status"], errors="coerce").astype("Int64")
    for field in ("elapsed_ms", "size"):
        frame[field] = pd.to_numeric(frame[field], errors="coerce")
    return frame


def filter_history(frame, method="", endpoint="", category="", start="", end="", search="", status=""):
    mask = pd.Series(True, index=frame.index, dtype=bool)
    if method and method != "All methods":
        mask &= frame["method"].eq(method)
    if endpoint:
        mask &= frame["url"].str.contains(endpoint, case=False, regex=False, na=False)
    if search:
        text = frame["method"].fillna("") + " " + frame["url"].fillna("") + " " + frame["outcome"].fillna("")
        mask &= text.str.contains(search, case=False, regex=False, na=False)
    if category in ("2xx", "3xx", "4xx", "5xx"):
        mask &= (frame["status"] // 100).eq(int(category[0])).fillna(False)
    elif category in ("Network error", "Invalid input"):
        mask &= frame["outcome"].eq(category)
    if status:
        status = status.strip().lower()
        if status in ("2xx", "3xx", "4xx", "5xx"):
            mask &= (frame["status"] // 100).eq(int(status[0])).fillna(False)
        elif status.isascii() and status.isdecimal() and len(status) == 3:
            mask &= frame["status"].eq(int(status)).fillna(False)
        else:
            mask &= False
    if start:
        mask &= frame["timestamp"].ge(pd.Timestamp(start, tz="UTC"))
    if end:
        mask &= frame["timestamp"].lt(pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1))
    return frame.loc[mask]


def history_summary(frame):
    total = len(frame)
    success = int(frame["outcome"].eq("Success").sum())
    samples = frame.loc[frame["status"].notna(), "elapsed_ms"].dropna().to_numpy(dtype=float)
    average, median, fastest, slowest = (
        (float(np.mean(samples)), float(np.median(samples)), float(np.min(samples)), float(np.max(samples)))
        if samples.size else (None, None, None, None)
    )
    return {
        "Total requests": total, "Successful": success, "Failed": total - success,
        "Success rate": success * 100 / total if total else None,
        "Average latency": average, "Median latency": median, "Fastest response": fastest,
        "Slowest response": slowest, "Unique endpoints": len(set(frame["url"].dropna()) - {""}),
    }


def benchmark_frame(report):
    return pd.DataFrame.from_records(
        ({"trial": run["name"], "workers": run["workers"], "method": report["method"], "target": report["target"], **row}
         for run in report["runs"] for row in run["samples"]),
        columns=("trial", "workers", "method", "target", "index", "status", "latency_ms", "outcome", "failure", "finished_s"),
    )


def export_csv(path, frame):
    """Use Pandas CSV writing and neutralize spreadsheet formulas in text fields."""
    exported = frame.copy()
    for column in exported.select_dtypes(include=["object", "string"]):
        exported[column] = exported[column].map(
            lambda value: "'" + value if isinstance(value, str) and value.lstrip(" \r\n\t").startswith(
                ("=", "+", "-", "@")) else value
        )
    try:
        with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
            exported.to_csv(stream, index=False)
    except OSError as error:
        LOGGER.error("CSV export failed (%s)", type(error).__name__)
        raise StorageError("Could not write the CSV report. Check folder access.") from error


def draw_chart(figure, name, frame, report, colors):
    figure.clear()
    figure.set_facecolor(colors["panel"])
    ax = figure.add_subplot(facecolor=colors["panel"])
    ax.set_title(name, color=colors["text"], loc="left", fontsize=13, pad=14, fontweight="bold")
    for spine in ax.spines.values():
        spine.set_color(colors["border"])
    ax.tick_params(colors=colors["muted"], labelsize=8)
    ax.xaxis.label.set_color(colors["muted"])
    ax.yaxis.label.set_color(colors["muted"])
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=colors["border"], alpha=0.55, linewidth=0.65)
    responses = frame.loc[frame["status"].notna()]
    drawn = _plot(ax, name, frame, responses, report, colors)
    if not drawn:
        ax.set_xticks([])
        ax.set_yticks([])
        prompt = "Run a benchmark to populate this chart." if name in CHARTS[-2:] else (
            "Send a request or broaden the filters to see data."
        )
        ax.text(0.5, 0.5, prompt, ha="center", va="center", transform=ax.transAxes, color=colors["muted"])
    return ax


def _plot(ax, name, frame, responses, report, colors):
    if name in CHARTS[-2:]:
        return _benchmark_plot(ax, name, report, colors)
    if frame.empty:
        return False
    palette = [colors["accent"], colors["blue"], colors["orange"], colors["purple"], colors["red"]]
    if name == CHARTS[0]:
        data = responses.dropna(subset=["timestamp", "elapsed_ms"]).sort_values("timestamp")
        if data.empty:
            return False
        from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
        locator = AutoDateLocator(minticks=3, maxticks=6)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))
        ax.xaxis.get_offset_text().set_color(colors["muted"])
        ax.plot(data["timestamp"], data["elapsed_ms"], color=palette[0], marker="o", markersize=4, linewidth=1.5)
        ax.set_ylabel("Latency (ms)")
    elif name == CHARTS[1]:
        counts = responses["status"].value_counts().sort_index().head(18)
        if counts.empty:
            return False
        status_colors = {2: colors["green"], 3: colors["blue"], 4: colors["orange"], 5: colors["red"]}
        ax.bar(counts.index.astype(str), counts, color=[status_colors.get(code // 100, palette[3]) for code in counts.index])
        ax.set_ylabel("Responses")
    elif name == CHARTS[2]:
        success = int(frame["outcome"].eq("Success").sum())
        ax.bar(("Successful", "Failed"), (success, len(frame) - success), color=(colors["green"], colors["red"]), width=0.46)
        ax.set_ylabel("Requests")
    elif name == CHARTS[3]:
        counts = frame["method"].value_counts()
        ax.bar(counts.index, counts, color=palette[1], width=0.55)
        ax.set_ylabel("Requests")
    else:
        data = responses.loc[responses["url"].ne("")].groupby("url")["elapsed_ms"].mean().nlargest(8).sort_values()
        if data.empty:
            return False
        from urllib.parse import urlsplit
        labels = []
        for index, url in enumerate(data.index, 1):
            parsed = urlsplit(url)
            endpoint = (parsed.netloc + parsed.path)[-31:]
            labels.append(f"{index}. {endpoint}")
        ax.barh(labels, data.to_numpy(), color=palette[0])
        ax.set_xlabel("Mean latency (ms)")
    return True


def _benchmark_plot(ax, name, report, colors):
    runs = report["runs"] if report else []
    if not runs:
        return False
    palette = (colors["accent"], colors["blue"])
    if name == CHARTS[-2]:
        ax.bar([run["name"] for run in runs], [run["metrics"]["wall_seconds"] for run in runs],
               color=palette[:len(runs)], width=0.43)
        ax.set_ylabel("Wall time (s)")
        return True
    series = [([row["latency_ms"] for row in run["samples"] if row["status"] is not None], run["name"], color)
              for run, color in zip(runs, palette)]
    all_values = [value for values, _, _ in series for value in values]
    if not all_values:
        return False
    bins = np.histogram_bin_edges(all_values, bins=min(15, max(3, len(all_values) // 3)))
    for values, label, color in series:
        if values:
            ax.hist(values, bins=bins, alpha=0.65, label=label, color=color)
    ax.set_xlabel("Latency (ms)")
    ax.set_ylabel("HTTP responses")
    ax.legend(facecolor=colors["panel"], edgecolor=colors["border"], labelcolor=colors["muted"], fontsize=8)
    return True
