# APIProbe architecture

## Components

```mermaid
flowchart LR
    Tk["Tkinter event loop"] --> Jobs["Job submission"]
    Jobs --> Request["HTTP request and assertions"]
    Jobs --> Benchmark["Benchmark coordinator"]
    Jobs --> Server["Demo server lifecycle"]
    Request --> HTTP["Requests transport"]
    Benchmark --> HTTP
    HTTP --> Demo["Loopback Student API or selected origin"]
    Request --> Queue["Thread-safe Queue"]
    Benchmark --> Queue
    Server --> Queue
    Queue -->|after polling| Tk
    Tk --> Store["Atomic JSON files"]
    Store --> Pandas["Pandas history analysis"]
    Benchmark --> NumPy["NumPy trial statistics"]
    Pandas --> Charts["Matplotlib in Tk"]
    NumPy --> Charts
```

`main.py` launches Tk, creates storage and configures rotating logs. Core transport, storage, benchmarking, server and analysis modules are usable without Tk. Screen widgets live under `api_probe/ui/`.

## Request execution

1. The builder collects a dictionary with a method, URL, lists of header and parameter rows, authentication, body, options and assertions.
2. `prepare()` resolves placeholders, validates the URL with `urlsplit()`, checks JSON using `json.loads()` and produces transport arguments. Omitting a content-type header lets the client infer one for the selected body mode.
3. `Jobs.submit()` starts the request worker. `execute_prepared()` opens a Requests session, verifies HTTPS certificates, follows at most eight requested redirects, and streams the final body into a bounded buffer. Cross-origin redirects strip explicit credential headers and Basic authentication.
4. The worker creates a response preview and evaluates assertion rules. It places the result or exception on the queue. `Jobs.poll()` runs in the Tk thread and hands results to the appropriate view.
5. The Tk thread saves a sanitized history record and displays the response and test results. An HTTP 404 or 500 has a response object and remains inspectable. A timeout or connection failure has an application error with no HTTP status.

## Tkinter and background workers

Only the main thread owns widgets. It polls `queue.Queue` with `after()`. A job registry allows one worker per job class, including interactive request, benchmark, server lifecycle and regex search. Cooperative cancellation sets a `threading.Event` that workers inspect before work and at available read checkpoints. Setup and teardown of the server are background jobs.

Conventional CPython builds hold the Global Interpreter Lock for Python bytecode. Threads can still overlap network I/O because blocking socket operations release the lock. The demo benefits from overlapping socket waits and bounded server delays. CPU-heavy Python work has different scaling. User regex evaluation runs in a short-lived, time-limited Python process because pathological regular-expression matching can monopolize a CPython thread.

## Performance trials

```mermaid
sequenceDiagram
    participant Tk
    participant Coordinator
    participant WorkQueue as Pending work
    participant Worker
    participant Server
    Tk->>Coordinator: Start validated trial
    Coordinator->>WorkQueue: Enqueue numbered samples
    loop Until work is exhausted or cancelled
      Worker->>WorkQueue: Take next index
      Worker->>Server: Send read-only request
      Server-->>Worker: Response or transport failure
      Worker-->>Coordinator: Queue sample
      Coordinator-->>Tk: Queue progress
    end
    Coordinator-->>Tk: NumPy metrics and report
```

A sequential phase has one HTTP worker. A concurrent phase has at most the configured number of workers and at most one worker per sample. The coordinator alone owns the results list and uses `time.perf_counter()` for phase time. Thread startup and shutdown are included. Cancelled in-flight samples have no completed result. `summarize()` calculates min, max, mean, median, population standard deviation and P90/P95/P99 over returned HTTP responses. Throughput counts all completed attempts per second, and success rate uses all completed attempts as its denominator. Cancelled or incomplete comparisons have no speedup.

## Storage and analysis

`Store.commit()` writes into a temporary file in the destination directory, flushes and syncs the file, and replaces the destination with the complete file. It then replaces in-memory state. Files are independent, so this provides per-file atomicity. One desktop instance should own a given data directory. Storage recovery preserves damaged files separately. History omits payloads, direct URL queries and recognized sensitive headers or parameters. Exported collections use a versioned JSON envelope.

`history_frame()` assigns columns, parses UTC timestamps and uses nullable integer status codes. `filter_history()` selects records by method, URL, status and date. `history_summary()` calculates aggregate measurements, and `draw_chart()` presents those records and the current trial. CSV output uses Pandas, and the current Matplotlib figure can be exported as PNG. Session-only environment values are kept in memory.

## Demonstration server

`DemoServer` owns a `ThreadingHTTPServer` bound to IPv4 loopback. A 24-slot semaphore bounds concurrent handlers. HTTP handlers validate payload bounds and student fields, return explicit HTTP status codes, and use `StudentStore` under a lock. Access logs record method, normalized route and status in a bounded deque without query strings or credential headers. The server uses an independent lock for metrics. The GUI periodically reads snapshots. The server supports the CRUD endpoints, delayed responses, redirects, size testing, echoing and error examples.
