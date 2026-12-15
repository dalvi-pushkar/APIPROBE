# Python syllabus mapping

| Unit | Concept | Application feature | Source and symbol | How the concept is used |
| --- | --- | --- | --- | --- |
| I | Objects and data types | Request configuration | api_probe/core/http.py · request_config | A dictionary groups strings, numeric defaults, booleans and lists into a reusable request value. |
| I | Lists and dictionaries | History and collections | api_probe/storage.py · Store | Lists preserve order while dictionaries store collection IDs, request metadata and configuration. |
| I | Tuples and sets | Methods, accepted fields and endpoints | api_probe/core/validation.py · METHODS, api_probe/server/demo.py · FIELDS, api_probe/analytics.py · history_summary | Tuples define fixed choices. Sets detect unexpected fields and count unique endpoints. |
| I | Strings and operators | Request and response classification | api_probe/core/http.py · prepare, Response.success | String normalization handles headers and methods. Numeric comparisons classify responses. |
| I | Numeric values and built-ins | Bounds and sampling | api_probe/core/validation.py · bounded, api_probe/core/benchmark.py · summarize | Integer limits constrain workers. Floating-point time and percentage calculations describe observed results. |
| II | Functions, scope and callbacks | Tk request execution | api_probe/ui/main.py · MainWindow.send_current | Callbacks close over one request configuration and dispatch task results through the job queue. |
| II | Positional, keyword and variable arguments | Request defaults and progress | api_probe/core/http.py · request_config, api_probe/ui/main.py · Jobs.submit | Keyword options override defaults. The progress callback forwards a variable-length set of fields. |
| II | Recursive data | Expandable JSON inspector | api_probe/ui/response.py · insert_json, fill_children, expand | Each expanded container creates child nodes through the same recursive rendering path. Nested branches expand lazily. |
| II | Modules and packages | Application layers | api_probe/core, api_probe/ui, api_probe/server | Packages separate HTTP and validation, interface code and the demonstration backend. |
| II | NumPy | Trial and history statistics | api_probe/core/benchmark.py · summarize, api_probe/analytics.py · history_summary | NumPy arrays support arithmetic means, medians, population standard deviations and latency percentiles. |
| II | Pandas | Filters, grouping and reporting | api_probe/analytics.py · history_frame, filter_history, _plot, export_csv | DataFrames provide dtypes, boolean masks, sorting, status counts, endpoint aggregation and CSV. |
| III | Files and context managers | JSON persistence and reports | api_probe/storage.py · read_json, write_json | Context managers close streams. A temporary file, flush, fsync and replace make each JSON write atomic. |
| III | Errors and custom exceptions | Transport and input feedback | api_probe/core/validation.py · ProbeError, InputError, NetworkError, Cancelled | Expected failures carry suitable messages and keep HTTP statuses separate from application errors. |
| III | Recovery | Damaged local files | api_probe/storage.py · Store._load | A bad file is preserved under a recovery name and defaults are written to the normal location. |
| III | Assertions | Internal invariants and tests | api_probe/server/demo.py · DemoHandler.read_route, tests/ | An internal route invariant uses assert. Tests check actual statuses, results and storage contents. |
| III | Command line | Optional CLI | main.py · parser, run_command | argparse handles subcommands, defaults, shaped arguments and help. |
| IV | Regular expressions | Environment placeholders, validation, search and assertions | api_probe/core/validation.py · VARIABLE, resolve, api_probe/core/assertions.py · regex_spans | Named placeholders are replaced from a dictionary. Patterns test response text in a time-limited process. |
| IV | Threads and cooperative cancellation | Request and benchmark work | api_probe/ui/main.py · Jobs, api_probe/core/benchmark.py · _phase | Workers use an Event for cancellation and communicate through Queue. |
| IV | Synchronization and GIL | Concurrent Student API | api_probe/server/demo.py · StudentStore, DemoHTTPServer | Locks guard student IDs, the dataset and log counters. A semaphore bounds handlers while I/O overlaps. |
| V | Tkinter and ttk | Desktop workbench | api_probe/ui/main.py · MainWindow, api_probe/ui/theme.py · apply | The main loop, grid layout, notebooks, panes and ttk styles support navigation and resizing. |
| V | HTTP web client | Requests, headers, credentials and responses | api_probe/core/http.py · prepare, execute_prepared | A verified HTTP client dispatches methods, encodes request parts and streams bounded responses. |
| V | HTTP server | Student demo API | api_probe/server/demo.py · DemoHTTPServer, DemoHandler | ThreadingHTTPServer accepts loopback connections and BaseHTTPRequestHandler implements routes and HTTP messages. |
