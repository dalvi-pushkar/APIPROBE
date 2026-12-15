"""Bounded response rendering, text search, and lazy JSON inspection."""

import json
import re
import tkinter as tk
from tkinter import filedialog, ttk

from api_probe.core.assertions import regex_spans
from api_probe.core.http import VIEW_LIMIT
from api_probe.core.validation import InputError, parse_json
from .widgets import buttons, clear_tree, color_text, replace_text, stretch, text_editor, tree_table

TOKEN = re.compile(
    r'(?P<key>"(?:[^"\\]|\\.)*"(?=\s*:))|(?P<string>"(?:[^"\\]|\\.)*")'
    r'|(?P<literal>\b(?:true|false|null)\b)|(?P<number>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
)
NO_JSON = object()


def byte_size(size):
    if size < 1024:
        return f"{size} B"
    return f"{size / 1024:.1f} KiB" if size < 1024 ** 2 else f"{size / 1024 ** 2:.1f} MiB"


def inspect(response):
    """Prepare bounded text and JSON for display from a worker thread."""
    raw = response.text(VIEW_LIMIT)
    if response.binary:
        raw = "Binary response. Use Save body to write the captured bytes."
    document = NO_JSON
    pretty = raw
    if not response.binary and not response.truncated and response.size <= VIEW_LIMIT:
        try:
            document = parse_json(raw)
        except InputError:
            pass
        else:
            pretty = json.dumps(document, indent=2, ensure_ascii=True)[:VIEW_LIMIT]
    return raw, pretty, document


class ResponsePanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Panel.TFrame", padding=(11, 8))
        self.app = app
        self.response = None
        self.document = NO_JSON
        self.contents = {}
        self.json_nodes = {}
        self.hits = []
        self.hit_index = -1
        self.revision = 0
        self.query = tk.StringVar()
        self.exact = tk.BooleanVar()
        self.regex = tk.BooleanVar()
        self.match = tk.StringVar()
        stretch(self, row=3)
        title = ttk.Frame(self, style="Panel.TFrame")
        title.grid(row=0, column=0, sticky="ew")
        title.columnconfigure(1, weight=1)
        ttk.Label(title, text="Response", style="Panel.Heading.TLabel").grid(row=0, column=0, sticky="w")
        self.status = ttk.Label(title, text="Ready", style="Panel.muted.TLabel")
        self.status.grid(row=0, column=1, padx=12, sticky="w")
        actions = ttk.Frame(title, style="Panel.TFrame")
        actions.grid(row=0, column=2, sticky="e")
        buttons(actions, [("Copy", self.copy, "Compact.TButton"), ("Save body", self.save, "Compact.TButton")])
        self.meta = ttk.Label(self, style="Panel.Quiet.TLabel")
        self.meta.grid(row=1, column=0, sticky="w", pady=(3, 5))
        search = ttk.Frame(self, style="Panel.TFrame")
        search.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        search.columnconfigure(0, weight=1)
        entry = ttk.Entry(search, textvariable=self.query, width=20)
        entry.grid(row=0, column=0, sticky="ew")
        entry.bind("<Return>", lambda _: self.search())
        ttk.Checkbutton(search, text="Case", variable=self.exact, style="Panel.TCheckbutton").grid(row=0, column=1, padx=7)
        ttk.Checkbutton(search, text="Regex", variable=self.regex, style="Panel.TCheckbutton").grid(row=0, column=2)
        ttk.Button(search, text="Find", command=self.search, style="Compact.TButton").grid(row=0, column=3, padx=(7, 0))
        ttk.Button(search, text="Next", command=self.next_hit, style="Compact.TButton").grid(row=0, column=4, padx=(5, 0))
        ttk.Label(search, textvariable=self.match, style="Panel.Quiet.TLabel", width=14).grid(row=0, column=5, padx=(7, 0))
        self.tabs = ttk.Notebook(self)
        self.tabs.grid(row=3, column=0, sticky="nsew")
        self.editors = {}
        for label in ("Pretty", "Raw", "Headers", "Request"):
            wrap, editor = text_editor(self.tabs, app.colors, height=5)
            self.tabs.add(wrap, text=label)
            self.editors[label] = editor
        wrap, self.tree = tree_table(self.tabs, (("value", "Value", 250, True),), hierarchy=True, height=5)
        self.tree.heading("#0", text="JSON key")
        self.tree.bind("<<TreeviewOpen>>", self.expand)
        self.tabs.add(wrap, text="JSON Tree")
        test_panel = ttk.Frame(self.tabs, style="Panel.TFrame", padding=6)
        stretch(test_panel, row=1)
        self.test_summary = ttk.Label(test_panel, text="No assertions run", style="Panel.Quiet.TLabel")
        self.test_summary.grid(row=0, column=0, sticky="w", pady=(0, 4))
        wrap, self.test_tree = tree_table(test_panel, (
            ("result", "Result", 62, False), ("check", "Assertion", 167, True),
            ("expected", "Expected", 118, True), ("actual", "Actual", 160, True),
        ), height=4)
        wrap.grid(row=1, column=0, sticky="nsew")
        self.tabs.add(test_panel, text="Tests")
        self.tabs.bind("<<NotebookTabChanged>>", self.on_tab)
        self.recolor()
        self.empty("Send a request to inspect its response here.")

    def recolor(self):
        colors = self.app.colors
        for editor in self.editors.values():
            color_text(editor, colors)
            editor.tag_configure("hit", background=colors["selected"], foreground=colors["accent"])
        for key, color in (("key", "blue"), ("string", "green"), ("number", "orange"), ("literal", "purple")):
            self.editors["Pretty"].tag_configure(key, foreground=colors[color])
        self.test_tree.tag_configure("pass", foreground=colors["green"])
        self.test_tree.tag_configure("fail", foreground=colors["red"])

    def empty(self, detail, *, status="Ready", tone="muted"):
        self.response = None
        self.document = NO_JSON
        self.status.configure(text=status, style=f"Panel.{tone}.TLabel")
        self.meta.configure(text="")
        self.contents = {"Pretty": detail, "Raw": "", "Headers": "", "Request": ""}
        self.refresh()
        self.tabs.select(0)
        self.show_tests([])

    def render(self, response, inspection, tests):
        self.response = response
        raw, pretty, self.document = inspection
        kind = {2: "green", 3: "blue", 4: "orange", 5: "red"}.get(response.status // 100, "muted")
        self.status.configure(text=f"{response.status} {response.reason}", style=f"Panel.{kind}.TLabel")
        bound = "  ·  capture limit reached" if response.truncated else (
            "  ·  preview limited" if response.size > VIEW_LIMIT or len(pretty) == VIEW_LIMIT else ""
        )
        self.meta.configure(text=f"{response.elapsed_ms:,.1f} ms  ·  {byte_size(response.size)}  ·  "
                                 f"{response.content_type or 'No content type'}{bound}")
        redirects = "\n".join(f"{code}  {url}" for code, url in response.redirects)
        details = f"{response.request['method']} {response.url}\nTimestamp (UTC)  {response.timestamp}\n\n"
        if redirects:
            details += f"Redirect chain\n{redirects}\nFinal URL  {response.url}\n\n"
        details += "\n".join(f"{key}: {value}" for key, value in response.request["headers"].items())
        self.contents = {"Pretty": pretty, "Raw": raw, "Headers": "\n".join(
            f"{key}: {value}" for key, value in response.headers.items()), "Request": details}
        self.refresh()
        if response.size == 0:
            replace_text(self.editors["Pretty"], "The server returned an empty body.", readonly=True)
        self.show_tests(tests)

    def refresh(self):
        self.revision += 1
        self.hits = []
        self.match.set("")
        for label, editor in self.editors.items():
            replace_text(editor, self.contents[label], readonly=True)
        if self.document is not NO_JSON:
            editor = self.editors["Pretty"]
            groups = {}
            for index, token in enumerate(TOKEN.finditer(self.contents["Pretty"][:65536])):
                if index >= 4500:
                    break
                groups.setdefault(token.lastgroup, []).extend((f"1.0+{token.start()}c", f"1.0+{token.end()}c"))
            for name, ranges in groups.items():
                editor.tag_add(name, *ranges)
        clear_tree(self.tree)
        self.json_nodes.clear()
        if self.document is NO_JSON:
            self.tree.insert("", "end", text="No complete JSON preview")
        else:
            self.insert_json("", "root", self.document, root=True)

    def insert_json(self, parent, key, value, root=False):
        if isinstance(value, (dict, list)):
            summary = f"{len(value)} keys" if isinstance(value, dict) else f"{len(value)} items"
            node = self.tree.insert(parent, "end", text=key, values=(summary,), open=root)
            if root:
                self.fill_children(node, value)
            elif value:
                self.json_nodes[node] = value
                self.tree.insert(node, "end", text="…")
        else:
            self.tree.insert(parent, "end", text=key, values=(json.dumps(value, ensure_ascii=True)[:400],))

    def fill_children(self, node, value):
        items = iter(value.items()) if isinstance(value, dict) else enumerate(value)
        from itertools import islice
        for key, item in islice(items, 150):
            self.insert_json(node, str(key), item)
        if len(value) > 150:
            self.tree.insert(node, "end", text=f"… {len(value) - 150} more items in Pretty or Raw")

    def expand(self, _):
        node = self.tree.focus()
        if node in self.json_nodes:
            self.tree.delete(*self.tree.get_children(node))
            self.fill_children(node, self.json_nodes.pop(node))

    def show_tests(self, tests):
        clear_tree(self.test_tree)
        passed = sum(test["passed"] for test in tests)
        self.test_summary.configure(text=(
            f"{'PASS' if passed == len(tests) else 'FAIL'}  ·  {len(tests)} total  ·  {passed} passed  ·  "
            f"{len(tests) - passed} failed" if tests else "No assertions run"
        ), style=("Panel.green.TLabel" if passed == len(tests) else "Panel.red.TLabel") if tests else "Panel.Quiet.TLabel")
        for test in tests:
            label = test["kind"] + (f" · {test['path']}" if test["path"] else "")
            self.test_tree.insert("", "end", values=("PASS" if test["passed"] else "FAIL", label,
                                                     test["expected"], test["actual"]),
                                  tags=("pass" if test["passed"] else "fail",))

    def on_tab(self, _):
        self.revision += 1
        self.hits = []
        self.match.set("")
        for editor in self.editors.values():
            editor.tag_remove("hit", "1.0", "end")

    def current(self):
        return self.tabs.tab(self.tabs.select(), "text")

    def search(self):
        if not self.response:
            return
        label = self.current()
        if label not in self.editors:
            self.tabs.select(0)
            self.after_idle(self.search)
            return
        query = self.query.get()
        editor = self.editors[label]
        editor.tag_remove("hit", "1.0", "end")
        self.hits.clear()
        if not query:
            self.match.set("")
            return
        self.revision += 1
        token = self.revision
        content = self.contents[label]
        pattern, exact = (query if self.regex.get() else re.escape(query)), self.exact.get()
        if self.regex.get():
            self.match.set("Searching…")
            self.app.find_regex(pattern, content, exact, lambda spans: self.show_hits(label, token, spans),
                                lambda error: self.search_error(token, error))
        else:
            from itertools import islice
            flags = 0 if exact else re.IGNORECASE
            spans = [match.span() for match in islice(re.finditer(pattern, content, flags), 1000)]
            self.show_hits(label, token, spans)

    def search_error(self, token, error):
        if token == self.revision:
            self.match.set("Search failed")
            self.app.show_error(error)

    def show_hits(self, label, token, spans):
        if token != self.revision:
            return
        editor = self.editors[label]
        ranges = []
        for start, end in spans:
            first, last = f"1.0+{start}c", f"1.0+{end}c"
            ranges.extend((first, last))
            self.hits.append(first)
        if ranges:
            editor.tag_add("hit", *ranges)
        self.match.set(f"{len(spans)}{'+' if len(spans) == 1000 else ''} matches")
        self.hit_index = -1
        self.next_hit()

    def next_hit(self):
        if self.hits:
            self.hit_index = (self.hit_index + 1) % len(self.hits)
            self.editors[self.current()].see(self.hits[self.hit_index])

    def copy(self):
        if not self.response:
            self.app.set_status("Send a request before copying a response.")
            return
        label = self.current()
        value = self.contents.get(label, self.contents["Pretty"])
        self.clipboard_clear()
        self.clipboard_append(value)
        self.app.set_status("Copied the displayed response view.")

    def save(self):
        if not self.response:
            self.app.set_status("Send a request before saving a response.")
            return
        if self.response.truncated:
            self.app.set_status("Only the captured first 4 MiB will be saved.")
        mime = self.response.content_type.lower()
        default = ".json" if "json" in mime else ".bin" if self.response.binary else ".txt"
        path = filedialog.asksaveasfilename(parent=self, title="Save response body", defaultextension=default,
                                            initialfile="response" + default)
        if path:
            try:
                with open(path, "wb") as stream:
                    stream.write(self.response.body)
            except OSError:
                self.app.show_error("The response could not be written. Check folder access.")
            else:
                limit = " (captured first 4 MiB)" if self.response.truncated else ""
                self.app.set_status(f"Response saved{limit}.")
