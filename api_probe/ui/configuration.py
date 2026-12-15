"""Environment editing and persistent application preferences."""

from copy import deepcopy
import tkinter as tk
from tkinter import messagebox, ttk

from api_probe.core.validation import InputError, METHODS, ProbeError, VARIABLE_NAME
from api_probe.storage import DEFAULTS, ident, validate_settings
from .widgets import buttons, clear_tree, form, nonempty_name, stretch, tree_table


class EnvironmentDialog:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.selected = None
        self.window = window = tk.Toplevel(app.root)
        window.title("Environments")
        window.transient(app.root)
        window.geometry("620x420")
        window.minsize(550, 360)
        stretch(window, row=2, column=1)
        ttk.Label(window, text="Environments", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 5))
        ttk.Label(window, text="Use {{variable}} in requests. Secret values last for this session.",
                  style="Quiet.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 8))
        sidebar, self.tree = tree_table(window, (), hierarchy=True, height=7)
        self.tree.column("#0", width=150, minwidth=100)
        sidebar.grid(row=2, column=0, sticky="ns", padx=(12, 6))
        self.tree.bind("<<TreeviewSelect>>", self.select)
        panel, self.variables = tree_table(window, (("name", "Variable", 145, True), ("value", "Value", 200, True)), height=7)
        panel.grid(row=2, column=1, sticky="nsew", padx=(0, 12))
        self.variables.bind("<Double-1>", lambda _: self.edit_variable())
        actions = ttk.Frame(window)
        actions.grid(row=3, column=0, columnspan=2, sticky="w", padx=12, pady=(7, 0))
        buttons(actions, [
            ("New environment", self.create, "Compact.TButton"), ("Rename", self.rename, "Compact.TButton"),
            ("Delete environment", self.delete, "Compact.TButton"), ("Set active", self.activate, "Compact.TButton"),
        ])
        actions = ttk.Frame(window)
        actions.grid(row=4, column=0, columnspan=2, sticky="ew", padx=12, pady=9)
        buttons(actions, [
            ("Add variable", self.add_variable, "Compact.TButton"), ("Edit variable", self.edit_variable, "Compact.TButton"),
            ("Remove variable", self.remove_variable, "Compact.TButton"), ("Close", window.destroy, "TButton"),
        ])
        window.bind("<Escape>", lambda _: window.destroy())
        self.refresh(self.store.environments["active"])
        window.grab_set()

    def current(self, values=None):
        values = self.store.environments if values is None else values
        return next((row for row in values["items"] if row["id"] == self.selected), None)

    def refresh(self, selected=None):
        clear_tree(self.tree)
        current = selected or self.selected
        active = self.store.environments["active"]
        for row in self.store.environments["items"]:
            self.tree.insert("", "end", iid=row["id"], text=("● " if row["id"] == active else "") + row["name"])
        if current and self.tree.exists(current):
            self.tree.selection_set(current)
            self.selected = current
        else:
            self.selected = None
        self.refresh_variables()
        self.app.sync_environments()

    def select(self, _):
        self.selected = (self.tree.selection() or [None])[0]
        self.refresh_variables()

    def refresh_variables(self):
        clear_tree(self.variables)
        current = self.current()
        if not current:
            return
        values = current["variables"].copy()
        if current["id"] == "demo":
            values["base_url"] = self.app.demo_url()
        secrets = self.store.secrets.get(current["id"], {})
        for key in sorted(set(values) | set(secrets)):
            self.variables.insert("", "end", iid=key,
                                  values=(key, "•••••••• (session secret)" if key in secrets else values[key]))
        self.variables.insert("", "end", iid="demo_url", values=("demo_url", self.app.demo_url() + " (built-in)"))

    def commit(self, values, *, selected=None, secrets=None):
        try:
            self.store.commit("environments", values)
        except ProbeError as error:
            self.app.show_error(error, parent=self.window)
            return
        if secrets is not None:
            self.store.secrets = secrets
        self.refresh(selected)

    def name(self, title, current=""):
        def validate(values):
            name = nonempty_name(values)
            if any(row["name"].casefold() == name.casefold() and row["name"] != current
                   for row in self.store.environments["items"]):
                raise InputError("An environment already has that name.")
            return name

        return form(self.window, title, [("name", "Name", current, None)], validate)

    def create(self):
        name = self.name("New environment")
        if name:
            new_id = ident()
            values = deepcopy(self.store.environments)
            values["items"].append({"id": new_id, "name": name, "variables": {}})
            self.commit(values, selected=new_id)

    def rename(self):
        values = deepcopy(self.store.environments)
        selected = self.current(values)
        if selected:
            name = self.name("Rename environment", selected["name"])
            if name:
                selected["name"] = name
                self.commit(values)

    def delete(self):
        values = deepcopy(self.store.environments)
        row = self.current(values)
        if row and messagebox.askyesno("Delete environment", f"Delete {row['name']} and its variables?", parent=self.window):
            values["items"].remove(row)
            if values["active"] == row["id"]:
                values["active"] = None
            secrets = deepcopy(self.store.secrets)
            secrets.pop(row["id"], None)
            self.commit(values, secrets=secrets)

    def activate(self):
        row = self.current()
        if row:
            self.commit({**self.store.environments, "active": row["id"]})

    def add_variable(self):
        self.change_variable(None)

    def edit_variable(self):
        key = (self.variables.selection() or [None])[0]
        if key:
            self.change_variable(key)

    def system_key(self, key):
        return key == "demo_url" or (key == "base_url" and self.selected == "demo")

    def change_variable(self, old):
        values = deepcopy(self.store.environments)
        row = self.current(values)
        if not row or self.system_key(old):
            return
        secret_map = deepcopy(self.store.secrets)
        variables = row["variables"]
        secrets = secret_map.setdefault(row["id"], {})

        def validate(selected):
            key = selected["key"].strip()
            if not VARIABLE_NAME.fullmatch(key) or self.system_key(key):
                raise InputError("Enter a variable name using letters, digits, dots, dashes or underscores.")
            if key != old and (key in variables or key in secrets):
                raise InputError("A variable already has that name.")
            selected["key"] = key
            return selected

        config = form(self.window, "Environment variable", [
            ("key", "Name", old or "", None),
            ("value", "Value", secrets.get(old, variables.get(old, "")), "secret"),
            ("secret", "Keep value in memory only", old in secrets, None),
        ], validate)
        if config:
            variables.pop(old, None)
            secrets.pop(old, None)
            destination = secrets if config["secret"] else variables
            destination[config["key"]] = config["value"]
            self.commit(values, secrets=secret_map)

    def remove_variable(self):
        key = (self.variables.selection() or [None])[0]
        values = deepcopy(self.store.environments)
        row = self.current(values)
        if key and row and not self.system_key(key):
            secrets = deepcopy(self.store.secrets)
            secrets.get(row["id"], {}).pop(key, None)
            row["variables"].pop(key, None)
            self.commit(values, secrets=secrets)


class SettingsDialog:
    def __init__(self, app):
        self.app = app
        self.window = window = tk.Toplevel(app.root)
        window.title("Settings")
        window.transient(app.root)
        window.resizable(False, False)
        panel = ttk.Frame(window, padding=16)
        panel.grid()
        ttk.Label(panel, text="Settings", style="Heading.TLabel").grid(row=0, column=0, columnspan=2,
                                                                     sticky="w", pady=(0, 8))
        self.fields = {}
        specs = (
            ("theme", "Appearance", ("Dark", "Light")), ("method", "Default method", METHODS),
            ("timeout", "Default timeout (seconds)", None), ("history_limit", "Stored history records", None),
            ("port", "Demo server port", None), ("benchmark_count", "Benchmark requests per trial", None),
            ("benchmark_workers", "Benchmark workers", None),
        )
        for row, (key, label, options) in enumerate(specs, 1):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            variable = self.fields[key] = tk.StringVar(value=str(app.store.settings[key]))
            widget = ttk.Combobox(panel, textvariable=variable, values=options, state="readonly", width=16) if options else (
                ttk.Entry(panel, textvariable=variable, width=18))
            widget.grid(row=row, column=1, sticky="ew", pady=4)
        self.note = ttk.Label(panel, style="Quiet.TLabel", text="Local files: " + str(app.store.directory), wraplength=390)
        self.note.grid(row=8, column=0, columnspan=2, sticky="w", pady=(5, 0))
        actions = ttk.Frame(panel)
        actions.grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))
        buttons(actions, [("Defaults", self.defaults, "TButton"),
                          ("Clear data", self.clear_data, "Danger.TButton"),
                          ("Cancel", window.destroy, "TButton"), ("Apply", self.apply, "Accent.TButton")])
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()

    def defaults(self):
        for key, value in DEFAULTS.items():
            self.fields[key].set(str(value))

    def apply(self):
        try:
            settings = validate_settings({key: value.get() for key, value in self.fields.items()})
            self.app.apply_settings(settings)
        except ProbeError as error:
            self.app.show_error(error, parent=self.window)
        else:
            self.window.destroy()

    def clear_data(self):
        if self.app.jobs_active():
            self.app.show_error("Wait for requests and benchmarks to finish before clearing data.", parent=self.window)
            return
        if messagebox.askyesno("Clear application data", "Delete stored requests, user collections, settings, "
                               "environments, and the current benchmark? Built-in samples will be restored.",
                               parent=self.window):
            try:
                self.app.clear_data()
            except ProbeError as error:
                self.app.show_error(error, parent=self.window)
            else:
                self.window.destroy()
