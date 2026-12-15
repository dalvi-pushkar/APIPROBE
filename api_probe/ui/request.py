"""HTTP request composition and assertion editing."""

import json
import tkinter as tk
from tkinter import messagebox, ttk

from api_probe.core.assertions import TYPES
from api_probe.core.http import SENSITIVE, redact_secrets, request_config, safe_url
from api_probe.core.validation import AUTH_TYPES, BODY_TYPES, METHODS, InputError, bounded, parse_json, resolve, validate_url
from .widgets import (
    PRESETS, RowEditor, buttons, clear_tree, color_text, form, replace_text, stretch, text_editor, tree_table,
)


class AssertionEditor(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=9, style="Panel.TFrame")
        self.rules = []
        stretch(self, row=1)
        actions = ttk.Frame(self, style="Panel.TFrame")
        actions.grid(row=0, column=0, sticky="w", pady=(0, 5))
        buttons(actions, [("Add assertion", self.add, "Compact.TButton"),
                          ("Edit", self.edit, "Compact.TButton"), ("Remove", self.remove, "Compact.TButton")])
        panel, self.tree = tree_table(self, (("kind", "Assertion", 180, True), ("path", "JSON path", 140, True),
                                             ("value", "Expected", 170, True)), height=3)
        panel.grid(row=1, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", lambda _: self.edit())

    def load(self, rules):
        self.rules = [rule.copy() for rule in rules]
        clear_tree(self.tree)
        for index, rule in enumerate(self.rules):
            self.tree.insert("", "end", iid=str(index), values=(rule["kind"], rule["path"], rule["expected"]))
        if not self.rules:
            self.tree.insert("", "end", iid="empty", values=("No assertions configured", "", ""))

    def selected(self):
        selection = self.tree.selection()
        return int(selection[0]) if selection and selection[0] != "empty" else None

    def add(self):
        if len(self.rules) >= 30:
            messagebox.showinfo("Assertions", "A request can hold up to 30 assertions.", parent=self)
        else:
            self.change()

    def edit(self):
        index = self.selected()
        if index is not None:
            self.change(index)

    def change(self, index=None):
        rule = self.rules[index] if index is not None else {"kind": TYPES[0], "path": "", "expected": ""}

        def validate(selected):
            if selected["kind"].startswith("JSON") and not selected["path"].strip():
                raise InputError("Enter a JSON path such as 0.name or students[0].name.")
            return selected

        updated = form(self, "Response assertion", [
            ("kind", "Assertion", rule["kind"], TYPES), ("path", "JSON path", rule["path"], None),
            ("expected", "Expected", rule["expected"], None),
        ], validate)
        if updated:
            rules = self.rules.copy()
            if index is None:
                rules.append(updated)
            else:
                rules[index] = updated
            self.load(rules)

    def remove(self):
        index = self.selected()
        if index is not None:
            rules = self.rules.copy()
            del rules[index]
            self.load(rules)


class RequestPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.saved = None
        self.title = tk.StringVar(value="New request")
        self.method = tk.StringVar()
        self.url = tk.StringVar()
        self.timeout = tk.StringVar()
        self.redirects = tk.BooleanVar()
        self.body_type = tk.StringVar()
        self.auth_type = tk.StringVar()
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        self.token = tk.StringVar()
        self.preview = tk.StringVar(value="")
        stretch(self, row=3)
        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, textvariable=self.title, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        utilities = ttk.Frame(header)
        utilities.grid(row=0, column=1, sticky="e")
        buttons(utilities, [("Preview URL", self.preview_url, "TButton"), ("New", self.clear, "TButton"),
                            ("Save request", app.save_request, "TButton")])
        address = ttk.Frame(self, padding=(8, 7), style="Panel.TFrame")
        address.grid(row=1, column=0, sticky="ew")
        address.columnconfigure(1, weight=1)
        self.method_box = ttk.Combobox(address, values=METHODS, textvariable=self.method, state="readonly", width=9)
        self.method_box.grid(row=0, column=0, padx=(0, 7), sticky="ns")
        self.entry = ttk.Entry(address, textvariable=self.url, style="URL.TEntry")
        self.entry.grid(row=0, column=1, sticky="ew")
        self.entry.bind("<Return>", lambda _: app.send_current())
        self.send = ttk.Button(address, text="Send  ↗", command=app.send_current, style="Accent.TButton")
        self.send.grid(row=0, column=2, padx=(8, 0), sticky="ns")
        self.cancel = ttk.Button(address, text="Cancel", command=app.cancel_request, state="disabled")
        self.cancel.grid(row=0, column=3, padx=(7, 0), sticky="ns")
        meta = ttk.Frame(self)
        meta.grid(row=2, column=0, sticky="ew", pady=(3, 5))
        meta.grid_remove()
        ttk.Label(meta, textvariable=self.preview, style="Quiet.TLabel").pack(side="left")
        self.preview.trace_add("write", lambda *_: meta.grid() if self.preview.get() else meta.grid_remove())
        self.tabs = ttk.Notebook(self)
        self.tabs.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        self.params = RowEditor(self.tabs, "Query parameter")
        self.headers = RowEditor(self.tabs, "Request header", PRESETS)
        self.tabs.add(self.params, text="Params")
        self.tabs.add(self.headers, text="Headers")
        self.setup_body()
        self.setup_auth()
        self.assertions = AssertionEditor(self.tabs)
        self.tabs.add(self.assertions, text="Assertions")
        self.setup_options()
        self.method.trace_add("write", self.color_method)
        self.url.trace_add("write", lambda *_: self.preview.set(""))
        self.clear()

    def setup_body(self):
        panel = ttk.Frame(self.tabs, padding=9, style="Panel.TFrame")
        stretch(panel, row=1)
        bar = ttk.Frame(panel, style="Panel.TFrame")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        box = ttk.Combobox(bar, textvariable=self.body_type, values=BODY_TYPES, state="readonly", width=9)
        box.grid(row=0, column=0, padx=(0, 8))
        ttk.Button(bar, text="Format JSON", command=self.format_body, style="Compact.TButton").grid(row=0, column=1)
        ttk.Button(bar, text="Clear", command=lambda: self.body.delete("1.0", "end"),
                   style="Compact.TButton").grid(row=0, column=2, padx=6)
        self.body_hint = ttk.Label(bar, style="Panel.Quiet.TLabel")
        self.body_hint.grid(row=0, column=3, sticky="w")
        wrap, self.body = text_editor(panel, self.app.colors, height=4)
        wrap.grid(row=1, column=0, sticky="nsew")
        self.body_type.trace_add("write", self.update_body_hint)
        self.tabs.add(panel, text="Body")

    def update_body_hint(self, *_):
        hint = {"None": "No payload will be sent.", "Form": "Use key=value&other=value.",
                "JSON": "Validated before sending.", "Text": "UTF-8 plain text."}
        self.body_hint.configure(text=hint.get(self.body_type.get(), ""))

    def setup_auth(self):
        panel = ttk.Frame(self.tabs, padding=10, style="Panel.TFrame")
        panel.columnconfigure(1, weight=1)
        ttk.Label(panel, text="Authentication", style="Panel.TLabel").grid(row=0, column=0, padx=(0, 12), sticky="w")
        ttk.Combobox(panel, textvariable=self.auth_type, values=AUTH_TYPES, state="readonly", width=20).grid(
            row=0, column=1, sticky="w")
        self.auth_fields = []
        for row, (label, variable, mask) in enumerate((("Username", self.username, ""),
                                                       ("Password", self.password, "*"), ("Token", self.token, "*")), 1):
            title = ttk.Label(panel, text=label, style="Panel.TLabel")
            entry = ttk.Entry(panel, textvariable=variable, show=mask, width=33)
            title.grid(row=row, column=0, sticky="w", pady=(4, 0))
            entry.grid(row=row, column=1, sticky="w", pady=(4, 0))
            self.auth_fields.append((title, entry))
        self.auth_type.trace_add("write", self.show_auth)
        self.tabs.add(panel, text="Auth")

    def show_auth(self, *_):
        current = self.auth_type.get()
        for index, pair in enumerate(self.auth_fields):
            for widget in pair:
                if (current == "Basic" and index < 2) or (current == "Bearer" and index == 2):
                    widget.grid()
                else:
                    widget.grid_remove()

    def setup_options(self):
        panel = ttk.Frame(self.tabs, padding=10, style="Panel.TFrame")
        ttk.Label(panel, text="Timeout (seconds)", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(panel, textvariable=self.timeout, width=12).grid(row=0, column=1, padx=12, sticky="w")
        ttk.Checkbutton(panel, text="Follow redirects", variable=self.redirects, style="Panel.TCheckbutton").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.tabs.add(panel, text="Options")

    def color_method(self, *_):
        self.method_box.configure(style=f"{self.method.get()}.TCombobox")

    def config(self):
        return request_config(
            self.method.get(), self.url.get().strip(), bounded(self.timeout.get(), 0.1, 120, "Timeout", float),
            params=[row.copy() for row in self.params.rows], headers=[row.copy() for row in self.headers.rows],
            body_type=self.body_type.get(), body=self.body.get("1.0", "end-1c"), auth_type=self.auth_type.get(),
            username=self.username.get(), password=self.password.get(), token=self.token.get(),
            assertions=[rule.copy() for rule in self.assertions.rules], redirects=self.redirects.get(),
        )

    def load(self, config, name="New request", saved=None):
        self.saved = saved
        self.title.set(name)
        for field in ("method", "url", "timeout", "redirects", "body_type", "auth_type", "username", "password", "token"):
            getattr(self, field).set(config[field])
        self.params.load(config["params"])
        self.headers.load(config["headers"])
        self.assertions.load(config["assertions"])
        replace_text(self.body, config["body"])
        self.body.edit_reset()

    def clear(self):
        settings = self.app.store.settings
        self.load(request_config(settings["method"], timeout=settings["timeout"]))
        self.tabs.select(self.params)
        self.entry.focus_set()

    def preview_url(self):
        try:
            url = resolve(self.url.get().strip(), self.app.variables())
            validate_url(url)
        except InputError as error:
            self.app.show_error(error)
            return
        from urllib.parse import urlencode
        try:
            variables = self.app.variables()
            params = [(resolve(row["key"], variables), resolve(row["value"], variables))
                      for row in self.params.rows if row["enabled"]]
        except InputError as error:
            self.app.show_error(error)
            return
        if params:
            base, fragment, tail = url.partition("#")
            url = base + ("&" if "?" in base else "?") + urlencode(params) + fragment + tail
        from urllib.parse import parse_qsl, urlsplit
        parts = urlsplit(url)
        if any(SENSITIVE.search(key) for key, _ in parse_qsl(parts.query, keep_blank_values=True)):
            url = safe_url(url) + " (query hidden)"
        url = redact_secrets(url, self.app.store.secret_values())
        self.preview.set(url[:100])
        self.app.set_status(url[:160])

    def format_body(self):
        try:
            value = parse_json(self.body.get("1.0", "end-1c"))
        except InputError as error:
            self.app.show_error(error)
            return
        replace_text(self.body, json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False))
        self.body_type.set("JSON")

    def recolor(self):
        color_text(self.body, self.app.colors)
