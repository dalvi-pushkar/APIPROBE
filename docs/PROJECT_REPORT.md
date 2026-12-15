# APIProbe
## A Python-Based Multithreaded REST API Testing, Benchmarking and Performance Analysis System

MCA course project

### 1. Abstract

APIProbe combines a REST request client, response inspector, API assertions, performance trials and analytical reports in a Python desktop application. A loopback Student API provides predictable resources and controlled error cases for offline evaluation. The application uses Tkinter, Requests, Python threading and queues, NumPy, Pandas and Matplotlib. The central experiment compares real sequential and concurrent HTTP requests against an equivalent delayed endpoint.

### 2. Introduction

REST applications communicate through HTTP messages. Examining the evidence in those messages helps developers understand system behavior and validate application contracts. Measuring the same workload under different scheduling conditions introduces response latency, wall time and throughput. This project combines these concepts in a local workbench whose implementation can be examined during a viva.

### 3. Problem statement

In a classroom, external services can change availability and behavior, while a general-purpose commercial tool does not expose the student's own implementation. The project needs a reproducible way to build requests, distinguish HTTP errors from client exceptions, measure I/O concurrency, and produce reports while demonstrating the prescribed Python topics.

### 4. Project objectives

- Implement a desktop HTTP client that supports the required methods, common body types and authentication.
- Execute interactive requests without blocking Tk and demonstrate controlled background cancellation.
- Preserve non-sensitive history and reusable collections in JSON files.
- Support regular-expression substitutions, response search and declarative assertions.
- Measure sequential and concurrent request trials with actual sampled results.
- Analyze stored history and export data, metrics and figures.
- Provide a self-contained demonstration and project-specific viva material.

### 5. Existing system

Postman and similar tools provide request building, collections, test execution and related workflow capabilities. Command-line clients such as curl provide direct access to HTTP. A classroom system can study the same protocol concepts with a smaller application, the source of its processing steps and a controlled local server.

### 6. Proposed system

APIProbe has a Tkinter request builder and response inspector, a hierarchical request library, local environments, API assertions, benchmark and analytics workspaces, and eight guided scenarios. The built-in Student API supplies resource operations, slow and large responses, redirects, and explicit error cases. The system uses local files for persistence and supports offline execution once installed.

### 7. Hardware requirements

A desktop or laptop that can run Windows and Python with Tk is sufficient. A display that can accommodate a 1010 × 690 application window is required. A multi-core processor is convenient but the Windows loopback experiments are I/O-bound and can overlap waits on a conventional CPython installation. Storage is needed for the virtual environment, JSON files and optional exports. Benchmark timing depends on machine load and scheduling.

### 8. Software requirements

- Windows with Python 3.11 or later and a working Tk installation.
- Requests for HTTP and certificate verification.
- NumPy for numerical statistics.
- Pandas for DataFrames, grouping and CSV reports.
- Matplotlib with the Tk canvas backend for charts.
- Standard-library modules including threading, queue, re, json, argparse, logging and http.server.

### 9. System architecture

The desktop main thread owns Tk widgets. Workers handle network I/O and server transitions. A queue returns events to the GUI, where Tk's scheduled polling dispatches callbacks. The HTTP transport, Student API, storage and numerical code are separate modules. The Student API uses a bounded ThreadingHTTPServer accessed through IPv4 loopback. See [Architecture](ARCHITECTURE.md) for component and sequence diagrams.

### 10. Module descriptions

| Module | Responsibility |
| --- | --- |
| Request builder | Method, URL, headers, parameters, body, authentication, timeout and redirects |
| Response inspector | Status, timing, size, headers, raw and pretty text, JSON tree, regex search and capture export |
| History and collections | Search, restore, filtering, editing, grouping and import or export |
| Environments | Named variable sets, active selection, URL preview and memory-only secret values |
| Assertions | Status, latency, MIME type, body, regex, JSON paths and size checks |
| Benchmark | Queued sequential, concurrent and comparison phases, cancellation, NumPy metrics and exports |
| Analytics | Typed Pandas frames, filters, summary cards and seven Matplotlib views |
| Demo server | Student CRUD and endpoints for successful, slow, redirected, large and erroneous responses |
| Guided demonstration | Automated academic scenarios driven through regular application workflows |
| Settings | Theme, defaults, local limits and data reset |

### 11. Implementation methodology

The transport validates methods, URL structure, headers, bodies and variables before network execution. Responses are read in chunks into a bounded buffer. A response with an HTTP error status remains a normal HTTP response object. Environment placeholders use a compiled regular expression, and declarative assertions operate on parsed response data. Running user regexes in a time-limited process prevents them from monopolizing the Tk process.

JSON persistence uses context managers and temporary files with replacement. The benchmark starts a bounded pool of workers and measures each phase with a monotonic clock. NumPy statistics use measured HTTP response latencies. Pandas assigns explicit types, filters history by user-selected criteria, groups records and writes CSV. The analytics workspace embeds Matplotlib directly inside Tk.

### 12. Testing methodology

The unittest suites cover validation, HTTP calls, response assertions, benchmark metrics, concurrency, cancellation, atomic JSON persistence, damage recovery and import validation. Network tests use ephemeral local ports. Persistence tests use temporary directories. A desktop integration test exercises the eight guided scenarios, PNG and report exports, charts, theme changes and shutdown. All 34 tests passed on Windows using Python 3.14.3. Both CLI subcommands were also exercised against a local demo server.

### 13. Results and evaluation

A Windows loopback measurement requested GET `/slow?delay=0.2` eight times per phase. The sequential phase used one worker and the concurrent phase used four. All 16 requests returned HTTP success.

| Observed metric | Sequential | Concurrent |
| --- | ---: | ---: |
| Completed requests | 8 | 8 |
| Wall-clock time | 1.662 s | 0.412 s |
| Throughput | 4.81 requests/s | 19.44 requests/s |
| Mean response latency | 207.6 ms | 204.7 ms |

The measured wall-time ratio was **4.04×**. This measurement reflects the configured server sleep and the overlapping waits on the test machine. Throughput increased sharply while mean individual latency changed by only a few milliseconds. Scheduling and load can change subsequent measurements.

### 14. Limitations

Cancellation is cooperative while socket operations are active. Response capture, display, and tree expansion have size bounds. The Student API and latest benchmark report keep their live data in memory. Collection exchange uses APIProbe's versioned JSON format. One application instance should own a particular data directory. Public environment values and saved request bodies use plaintext JSON, so credentials belong in session-only variables.

### 15. Future enhancements

Potential extensions include durable opt-in trial history, a saved benchmark comparison across sessions, pagination within large JSON trees and more accessible keyboard navigation. These extensions would preserve the present separation among data, analysis and GUI code.

### 16. Conclusion

APIProbe delivers an offline environment for studying REST behavior, validation, exception handling, Tk event processing, background workers and numerical analysis. Its measured local comparison shows how I/O overlap affects throughput and wall time. The tagged syllabus examples, guided scenarios and unit tests make the implementation practical to demonstrate and discuss.
