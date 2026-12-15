# APIProbe

**APIProbe — A Python-Based Multithreaded REST API Testing, Benchmarking and Performance Analysis System**

APIProbe is a Windows-compatible desktop workbench for an MCA course project. It addresses a practical teaching problem. A reviewer can observe how a Python client builds and sends HTTP requests, receives and validates responses, compares sequential with concurrent I/O, and turns measured results into reports. A built-in Student API makes the presentation reproducible without an internet connection after installation.

## Features

- Build GET, POST, PUT, PATCH, DELETE, HEAD and OPTIONS requests with query parameters, headers, JSON, plain text, form data, Basic authentication or Bearer authentication.
- Inspect status, timing, size, headers, final URL and redirect history. Search displayed text with literal or regular-expression matching, expand a JSON tree, and copy or save captured content.
- Keep local request history and reusable collections. Manage environment variables, including session-only values, and attach declarative assertions to requests.
- Measure sequential, concurrent and comparison trials. Inspect latency percentiles, throughput, failure categories and speedup. Cancel runs cooperatively and export samples or reports.
- Filter stored history with Pandas and view seven embedded Matplotlib charts. Export CSV, JSON or PNG from the relevant workspace.
- Run the loopback Student API and eight guided academic scenarios. Switch between dark and light appearance in Settings.

## Installation on Windows

Use a Python 3.11 or later installation that includes Tk. From the project directory in PowerShell, create and activate a virtual environment.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

If activation is unavailable, invoke the virtual environment interpreter directly.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

The only direct external packages are Requests, NumPy, Pandas and Matplotlib. Tkinter and ttk ship with standard Windows Python builds. Installation needs access to the package index or a local wheel cache. The demo runs offline once dependencies are installed.

On Windows, APIProbe creates settings, history, environments, collections and rotating logs under `%LOCALAPPDATA%\APIProbe`. Use `python main.py --data-dir .\data` to keep an isolated data set in the workspace. Damaged JSON is moved to a recovery copy and replaced with defaults.

## First request

1. Open **Demo Server** and choose **Start server**. The default address is `http://127.0.0.1:8080`. Change the port in the server workspace if it is occupied.
2. Open **Request** and double-click **Health Check** in **Demo Student API**, or set GET and type `{{demo_url}}/health`. Choose **Send**.
3. Inspect **Pretty**, **Headers** and **Request**. Open **Tests** to see the saved status assertion.
4. Try **Create Student** with its sample JSON or build your own request in **Body**. **Params** and **Headers** support row toggles and duplicate query keys.
5. Use **Manage** beside the environment selector to create variables. Mark credentials as **Keep value in memory only**, and reference the variable from a supported request field. Use **Preview URL** to check the resolved destination.
6. Save a request with **Save request**. Reopen it from its collection, edit it and save it again. Use the sidebar **Manage** menu to rename, duplicate, move or delete saved requests.

History saves status, timing, size, outcome and restorable request metadata. It omits request bodies, query strings typed in URLs and recognized credential fields. Collections retain their request templates and body text for replay and omit literal authentication fields. Use placeholders in saved templates and keep secrets out of JSON bodies, URLs, assertion literals and unrecognized custom headers. Public environment values are stored in JSON. Session secrets are cleared when the application exits.

## Benchmarks and analytics

1. With the server running, open **Benchmark**. The initial target is `{{demo_url}}/slow?delay=0.2`.
2. Select **Comparison**, choose a request count and worker count, and start. The same configuration is sent serially and then with the configured bounded worker pool.
3. Compare latency, completed requests, HTTP errors, network failures, throughput and wall time. Use **View charts** for the wall-time comparison and use the chart selector for the latency distribution.
4. Use **Export CSV** for individual benchmark samples and **Export JSON** for samples and metrics. Analytics can export the filtered history, summary metrics or the current chart.

Trials use GET, HEAD or OPTIONS, with at most 120 requests per trial and 12 workers. Benchmark only systems you own or have permission to test. Non-loopback targets require confirmation from the GUI. Redirects are disabled for benchmark trials, so both phases measure the configured target.

Latency metrics include returned HTTP responses, including HTTP errors. Transport failures count toward failures and completed throughput but are excluded from response latencies. Cancelled in-flight samples are omitted. A full comparison calculates speedup as sequential wall time divided by concurrent wall time. Individual latency and throughput describe different measurements.

## Command line and tests

```powershell
python main.py --help
python main.py request http://127.0.0.1:8080/health
python main.py benchmark http://127.0.0.1:8080/slow?delay=0.2 --count 8 --workers 4
python -m unittest discover -s tests -v
```

Keep the demo server running in the GUI for the CLI examples. CLI benchmarks are restricted to loopback targets. Automated tests start their own loopback servers on ephemeral ports and isolate storage in temporary directories. The Tk smoke test requires a display.

## Project structure

| Path | Responsibility |
| --- | --- |
| `main.py` | GUI and argparse entry points, local data path, rotating log setup |
| `api_probe/core/` | Request validation, HTTP transport, assertions and bounded benchmarking |
| `api_probe/ui/` | Tkinter workspaces, worker orchestration and academic scenarios |
| `api_probe/server/demo.py` | Loopback server, protocol handlers and synchronized Student API data |
| `api_probe/storage.py` | Atomic JSON persistence, recovery and collections exchange |
| `api_probe/analytics.py` | DataFrames, filters, CSV export and chart generation |
| `tests/` | Automated unit, loopback integration and desktop workflow tests |
| `docs/` | Academic report, architecture, syllabus mapping, timed demo and viva questions |

## Known limitations

- Python cannot immediately interrupt a thread waiting for a socket. Cancellation stops new work and takes effect at a network or worker checkpoint. DNS resolution and sockets can outlast the configured timeout before control returns.
- Response capture is capped at 4 MiB. Text views show up to 256 KiB of input, and the JSON tree shows up to 150 children per branch. The saved response file contains the captured bytes. Parsed JSON and regex work is bounded for the desktop viewer.
- The latest benchmark stays in memory until it is reset or the app closes. Export results to retain them. History records are persistent and capped by Settings.
- Student records are in memory and reset on server restart. Collections exchange uses APIProbe JSON version 1. The default desktop layout requires a 1010 × 690 window.

For the MCA presentation, see the [timed demonstration guide](docs/DEMONSTRATION_GUIDE.md), [syllabus mapping](docs/SYLLABUS_MAPPING.md), and [viva questions](docs/VIVA_QUESTIONS.md).
