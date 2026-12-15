# 11-minute academic demonstration

## Prepare before the presentation

Activate the virtual environment and run `python main.py`. Open **Guided Demo** to confirm that all eight scenarios are listed. In **Demo Server**, check the chosen port and select **Start server**, then **Reset students** if you previously ran the demonstration. The URLs below assume port 8080. The `{{demo_url}}` placeholder tracks the running port.

## 0:00–1:00 · Introduce the project

“APIProbe is my Python-based REST API testing and performance analysis workbench. It lets me build an HTTP request, inspect what a server actually returns, and compare the throughput and latency of sequential and concurrent requests. The local Student API makes these concepts demonstrable offline. I’ll show how the GUI, network worker, local server, storage and analytics fit together.”

Explain the project problem. A student needs to see the complete flow behind a developer tool, from construction of a URL and headers through real client–server execution, exception handling and statistical reporting. The code and a local service make that flow observable.

## 1:00–2:20 · Successful HTTP communication

1. In **Demo Server**, show **Running**, the local address and the access log.
2. Choose **Guided Demo → HTTP communication → Run**. This sends GET to `{{demo_url}}/students` (`http://127.0.0.1:8080/students`).
3. Show the green HTTP 200, elapsed time and size. Open **Pretty**, expand the root in **JSON Tree**, and open **Tests**. Expect two passing checks for status and the first student's name field.
4. Describe the returned list of dictionaries, structured URL parsing and the network worker returning a result to Tk through a queue.

## 2:20–3:30 · Create a student

1. Choose **Guided Demo → Create a student → Run**. It sends POST to `{{demo_url}}/students` followed by a GET to the same endpoint.
2. The POST sends this JSON payload. Select **History** to see HTTP 201 followed by a 200 for the refreshed list.

```json
{"name": "Ira Mehta", "course": "MCA", "year": 1}
```

3. Show the new student in the GET result. Explain request body validation, content type and server-side field validation. For a manual replay, double-click **Create Student**, open **Body**, and choose **Send**. The server allocates a new ID each time.

## 3:30–4:50 · Validation and exceptions

1. Choose **Guided Demo → Exception handling → Run**.
2. Explain each case as it runs. The FTP URL and incomplete JSON are input failures. A reserved loopback port with no listener gives a connection failure. GET `{{demo_url}}/notfound` and GET `{{demo_url}}/error` return inspectable HTTP 404 and 500 responses.
3. Open **History** to show two validation attempts, the transport attempt and the two HTTP status records. Restore one entry if time permits.
4. Explain how an HTTP status belongs to a server message and how Python exceptions represent problems obtaining or preparing that message.

## 4:50–5:40 · GUI responsiveness

1. Choose **Guided Demo → Multithreading → Run**. The request targets `{{demo_url}}/slow?delay=2`.
2. Switch to **Demo Server** while the request is in progress. Return to **Request** to see the completed result.
3. Explain that Tk receives events on the main thread while Python's worker waits on network I/O. **Cancel** sets an event; an active socket operation must return before the worker can stop.

## 5:40–7:30 · Measure concurrency

1. Choose **Guided Demo → Sequential vs concurrent → Run**. The configured target is `{{demo_url}}/slow?delay=0.2`, with eight requests per trial and four concurrent workers.
2. Show the completed count, failed count and trial wall times. Compare the mean, median, P95, throughput and speedup. The values come from this run. Select **View charts** for the wall-time chart.
3. Explain the ratio of sequential wall time to concurrent wall time. Compare average latency with requests per second. The latter includes the overlap across worker threads.

## 7:30–8:20 · Regular expressions

1. Choose **Guided Demo → Regular expressions → Run**. The app resolves the URL and highlights name fields in the Pretty JSON using `"name"\s*:\s*"[^"]+"`.
2. Show the selected **Regex** option, match count and **Next** action. Use **Preview URL** to show the running loopback address.
3. Explain that one regex finds placeholders and another searches the returned text. The expression is time-limited to keep the desktop available.

## 8:20–9:30 · Analysis and reports

1. Choose **Guided Demo → NumPy and Pandas → Run**. This records a health response, runs the small pair of benchmarks and opens **Analytics**.
2. Apply a method or status filter and inspect the summary counters. Select **Response time trend** and **Benchmark latency distribution** from the chart menu.
3. Explain that Pandas filters and groups real history and that NumPy handles latency statistics. Point out why responses with HTTP error codes enter latency calculations and why connection failures do not.

## 9:30–10:35 · File handling

1. Choose **Guided Demo → File handling → Run**. Confirm the path in the CSV save dialog.
2. Open **Collections** and show **Academic Walkthrough → Saved Health Check**. Open **History** to show the recorded request. Open the CSV in a local editor if needed.
3. Explain JSON context-managed file operations and replacement-based writes. Briefly describe history sanitization and session-only environment values.

## 10:35–11:00 · Close

Summarize the five Python syllabus units and the distinction between measuring a request in isolation and measuring throughput across several workers. Mention the response capture cap, in-memory benchmark report and controlled local server. End on the request or benchmark screen with measured results visible.

## Backup procedure

- **Port conflict:** Change **Loopback port** in **Demo Server**, start the server, then rerun the step. Prefer `{{demo_url}}` for the URLs.
- **Connection failure:** Verify **Running**, send GET `{{demo_url}}/health` manually and retry.
- **Unexpected student list:** Select **Reset students** and replay **Create a student**.
- **Busy operation:** Wait for its result or select **Cancel** or **Stop**. A delayed demo request returns after at most three seconds of server delay.
- **GUI setup issue:** Check `python -m tkinter` for a working Tk install. With a local demo server already running, use `python main.py request http://127.0.0.1:8080/health` or run the automated suite, which starts its own isolated servers.
- **Time shortage:** Show scenarios 1, 3, 5 and 8 in that order. Together they cover the request flow, error handling, real concurrency and persistent reporting.
