# APIProbe viva questions and answers

## Python fundamentals and structure

1. **Why is a request configuration a dictionary?** Each field has a descriptive name and can hold a different type. The structure also maps naturally to JSON for saved requests.
2. **Where are lists useful?** History is an ordered list, collections contain ordered request lists, and the benchmark coordinator assembles an ordered list of samples.
3. **Why are query parameters represented as rows?** A list can keep duplicate keys and their order. Each row also carries an enabled flag.
4. **Where is a set useful?** The server uses a set of accepted fields to detect unrecognized input. Analytics counts distinct endpoint strings using a set.
5. **What is immutable in the request code?** The tuple of supported HTTP methods is a fixed set of choices for the client and the interface.
6. **Where are keyword arguments useful?** The request factory accepts a method and URL plus optional keyword overrides such as headers, body type and timeout.
7. **How does the GUI use function objects?** Buttons receive callable commands, and the job queue retains callbacks that the Tk thread invokes on completion.
8. **Where is a closure used?** The callbacks created in the request handler capture the particular request configuration and optional guided-demo continuation.
9. **Why separate packages?** It keeps HTTP transport, the local server and the desktop interface independently understandable and testable.
10. **How do you traverse nested JSON?** Assertions walk a parsed path through dictionaries and lists. The tree creates children lazily and reuses the same rendering function on nested containers.

## Files, exceptions and regular expressions

11. **What does a file context manager do?** It closes the file when the block exits, including on error. APIProbe uses it for JSON reads, writes and CSV exports.
12. **How are important writes made atomic?** APIProbe writes a sibling temporary file, flushes and syncs it, then replaces the target. A reader sees the previous complete file or the new one.
13. **What happens if a local JSON file is corrupted?** The data loader preserves the file under a damaged-file name, restores defaults and reports the recovery.
14. **Why define custom exceptions?** Input errors, network errors, cancellations and storage errors need distinct handling and display messages.
15. **Is HTTP 404 a Python exception in APIProbe?** It is an HTTP response with a status and possible body. The transport returns it to the inspector for analysis.
16. **What does argparse provide?** It parses the optional request and benchmark subcommands, accepts typed flags and generates usage help.
17. **How is a placeholder recognized?** A compiled expression identifies double curly braces, optional whitespace and a variable name. A substitution callback retrieves its value.
18. **What happens when a placeholder is undefined?** Preparation raises a descriptive input error before the network operation starts.
19. **How is regex made responsive?** The pattern and text are passed to a short-lived Python process. The caller limits execution to two seconds and returns an error for a timeout or invalid pattern.
20. **What is a Tk text tag?** It is a named style applied to text ranges. APIProbe uses tags for JSON token colors and search matches.

## GUI, threading and synchronization

21. **Why use Tkinter and ttk?** They provide the standard Python desktop toolkit and themed widgets while satisfying the project syllabus.
22. **What owns the widgets?** The main thread owns Tk widgets and handles events, callbacks and screen rendering.
23. **Why use a queue?** A thread-safe queue allows worker threads to publish structured results and progress for the UI to consume.
24. **How are queue messages processed?** A Tk `after()` callback drains a bounded number of messages at each poll and calls the associated UI handlers.
25. **What is cooperative cancellation?** A shared Event tells workers to stop at checkpoints. It is safe for already-running operations to return and release their resources.
26. **What does the GIL do?** In conventional CPython builds it controls access to Python bytecode execution. Threads can overlap waits because blocking socket calls release it.
27. **What data needs a lock?** The demo server's student dictionary, its next ID and the access metrics can be shared by several request handlers.
28. **Why use a semaphore in the demo server?** It controls the number of simultaneously active handlers and limits resource use.
29. **Why can the benchmark produce different sequential and concurrent wall times?** Sequential requests wait one after the other. Several concurrent workers overlap much of the configured server delay.
30. **How does the GUI remain usable during a delayed call?** The socket work takes place on a background worker. The Tk event loop continues to process navigation, drawing and input.

## HTTP and REST

31. **How do PUT and PATCH differ in the Student API?** PUT needs the complete student representation. PATCH updates fields supplied by the client.
32. **Why does POST return 201?** A successful creation allocates a new student resource. Its URI appears in the Location header.
33. **What is special about HEAD?** It returns the headers for a GET-style response with no message body.
34. **What is the role of OPTIONS?** In the demo it exposes the methods supported by a resource using the Allow header.
35. **What is the difference between Basic and Bearer authentication?** Basic sends encoded username and password credentials. Bearer supplies a token in the Authorization header. HTTPS protects credentials in transit.
36. **Why bind the demonstration server to 127.0.0.1?** The sample API is intended for use by local processes on the review machine.
37. **What happens when the response is binary or very large?** The inspector provides a limited preview or binary notice. The Save body command writes the captured bytes with a 4 MiB cap.
38. **Why keep certificate verification enabled?** It confirms the server's TLS identity using trusted certificate authorities and surfaces verification failures.

## NumPy, Pandas and measurement

39. **Why use time.perf_counter()?** It is a monotonic, high-resolution clock appropriate for elapsed intervals.
40. **Which latency samples are included?** All completed HTTP responses are included, including HTTP error statuses. Transport errors contribute to failure counts without an HTTP latency.
41. **What does P95 mean?** It estimates the latency threshold at or below which about 95 percent of samples fall, using NumPy's percentile interpolation.
42. **What does standard deviation describe?** It summarizes dispersion around the mean. APIProbe uses the population convention for the collected sample set.
43. **How is throughput different from latency?** Throughput counts completed attempts per second of wall time. Latency is the duration of an individual request.
44. **How do you calculate speedup?** Divide sequential wall-clock time by concurrent wall-clock time for the same completed request count.
45. **Why might more workers increase latency?** A target can queue work, contend for connections or hit shared capacity limits while processing more requests overall.
46. **What does Pandas add?** It provides typed DataFrames, boolean filters, groups, sorted summaries and CSV generation.
47. **How do you test results without an external service?** Tests use ephemeral loopback ports, local Student API handlers, controlled delays and isolated temporary data paths.
48. **What limits reproducibility?** Thread scheduling, machine load and socket timings vary across runs. The underlying configurations and measurements remain observable.

## Postman already exists. Why did you build APIProbe?

49. **What is APIProbe's purpose?** APIProbe is an educational implementation for the MCA Python syllabus. Its purpose is to show how request construction, HTTP transport, thread communication, local storage, validation and statistical reporting work together in code a student can explain. Postman is a commercial product with a broader collaboration and API lifecycle feature set. APIProbe concentrates on traceable offline exercises and a real sequential-versus-concurrent comparison.
50. **What would you extend next?** I would add optional benchmark history persistence, pagination within the JSON tree and richer chart comparisons after expanding the regression tests.
