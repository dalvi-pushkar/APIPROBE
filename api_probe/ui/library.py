"""Collections and persistent request history in the left sidebar."""

from copy import deepcopy
from datetime import date
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from api_probe.analytics import export_csv, filter_history, history_frame
from api_probe.core.http import collection_config
from api_probe.core.validation import InputError, METHODS, ProbeError
from api_probe.storage import demo_collection, ident, validated_collections, write_json
from .theme import METHOD_COLORS
from .widgets import buttons, clear_tree, form, nonempty_name, stretch, tree_table


class LibraryPanel(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Rail.TFrame", padding=(10, 13))
        self.app = app
        self.store = app.store
        stretch(self, row=2)
        title = ttk.Frame(self, style="Rail.TFrame")
        title.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        title.columnconfigure(0, weight=1)
        ttk.Label(title, text="Workspace", style="Rail.Heading.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(title, text="+ Collection", command=self.create, style="Compact.TButton").grid(row=0, column=1)
        self.count = ttk.Label(self, style="Rail.Quiet.TLabel")
        self.count.grid(row=1, column=0, sticky="w", pady=(0, 9))
        tabs = self.tabs = ttk.Notebook(self)
        tabs.grid(row=2, column=0, sticky="nsew")
        self.build_collections()
        self.build_history()
        self.refresh_collections()
        self.refresh_history()

    def build_collections(self):
        panel = ttk.Frame(self.tabs, style="Panel.TFrame", padding=5)
        stretch(panel)
        wrap, self.tree = tree_table(panel, (), hierarchy=True, height=14)
        self.tree.column("#0", width=215)
        wrap.grid(row=0, column=0, sticky="nsew")
        tools = ttk.Frame(panel, style="Panel.TFrame")
        tools.grid(row=1, column=0, sticky="ew", pady=(6, 2))
        buttons(tools, [("Import", self.import_file, "Compact.TButton"),
                        ("Export", self.export_file, "Compact.TButton"),
                        ("Manage", self.collection_menu, "Compact.TButton")])
        self.tree.bind("<Double-1>", lambda _: self.open_saved())
        self.tree.bind("<Return>", lambda _: self.open_saved())
        self.tree.bind("<Button-3>", self.collection_menu)
        self.tabs.add(panel, text="Collections")

    def build_history(self):
        panel = ttk.Frame(self.tabs, style="Panel.TFrame", padding=5)
        stretch(panel, row=2)
        self.search = tk.StringVar()
        self.method = tk.StringVar(value="All methods")
        self.status = tk.StringVar()
        self.options = {"start": "", "end": "", "sort": "Newest first"}
        ttk.Entry(panel, textvariable=self.search, width=18).grid(row=0, column=0, sticky="ew", pady=(0, 4))
        filters = ttk.Frame(panel, style="Panel.TFrame")
        filters.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        ttk.Combobox(filters, values=("All methods", *METHODS), textvariable=self.method, state="readonly",
                     width=11).grid(row=0, column=0, sticky="w")
        self.status_box = ttk.Combobox(filters, textvariable=self.status,
                                      values=("", "200", "201", "204", "404", "500", "2xx", "3xx", "4xx", "5xx"), width=6)
        self.status_box.grid(row=0, column=1, padx=(4, 0))
        ttk.Button(filters, text="Filter", command=self.history_options, style="Compact.TButton").grid(
            row=0, column=2, padx=(4, 0))
        wrap, self.history = tree_table(panel, (
            ("status", "Code", 56, False), ("request", "Request", 143, True),
        ), height=11)
        wrap.grid(row=2, column=0, sticky="nsew")
        self.history.bind("<Double-1>", lambda _: self.restore_history())
        self.history.bind("<Return>", lambda _: self.restore_history())
        self.history.bind("<Button-3>", self.history_menu)
        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.grid(row=3, column=0, sticky="ew", pady=(5, 2))
        buttons(actions, [("Restore", self.restore_history, "Compact.TButton"),
                          ("Actions", self.history_menu, "Compact.TButton")])
        self.history_hint = ttk.Label(panel, text="Search URL or method", style="Panel.Quiet.TLabel")
        self.history_hint.grid(row=4, column=0, sticky="w", padx=2)
        for variable in (self.search, self.method, self.status):
            variable.trace_add("write", lambda *_: self.queue_refresh())
        self.refresh_token = None
        self.tabs.add(panel, text="History")

    def recolor(self):
        for method, color in METHOD_COLORS.items():
            self.tree.tag_configure(method, foreground=self.app.colors[color])
        for outcome, color in (("Success", "green"), ("HTTP error", "orange"),
                               ("Network error", "red"), ("Invalid input", "red")):
            self.history.tag_configure(outcome, foreground=self.app.colors[color])

    def queue_refresh(self):
        if self.refresh_token is not None:
            self.after_cancel(self.refresh_token)
        self.refresh_token = self.after(130, self.refresh_history)

    def update_count(self):
        collections = len(self.store.collections)
        requests = sum(len(item["requests"]) for item in self.store.collections)
        self.count.configure(text=f"{collections} {'collection' if collections == 1 else 'collections'}  ·  "
                                  f"{requests} saved {'request' if requests == 1 else 'requests'}")

    def refresh_collections(self, selected=None):
        existing = self.tree.get_children()
        open_nodes = {item for item in existing if self.tree.item(item, "open")}
        current = selected or (self.tree.selection() or [None])[0]
        clear_tree(self.tree)
        for collection in self.store.collections:
            cid = "c:" + collection["id"]
            self.tree.insert("", "end", iid=cid, text=collection["name"],
                             open=cid in open_nodes or not existing and collection["id"] == "local-demo")
            for request in collection["requests"]:
                method = request["config"]["method"]
                self.tree.insert(cid, "end", iid="r:" + request["id"], tags=(method,),
                                 text=f"{method:<7} {request['name']}")
        if current and self.tree.exists(current):
            self.tree.selection_set(current)
            self.tree.see(current)
        self.update_count()
        self.recolor()

    def selection(self):
        rows = self.tree.selection()
        if not rows:
            return None, None
        if rows[0].startswith("c:"):
            return rows[0][2:], None
        return self.tree.parent(rows[0])[2:], rows[0][2:]

    def lookup(self, collection_id, request_id=None, data=None):
        if data is None:
            data = self.store.collections
        collection = next((item for item in data if item["id"] == collection_id), None)
        request = next((item for item in collection["requests"] if item["id"] == request_id), None) if collection else None
        return collection, request

    def commit(self, values, selection=None):
        try:
            validate = validated_collections(values)
            self.store.commit("collections", validate)
        except ProbeError as error:
            self.app.show_error(error)
            return False
        self.refresh_collections(selection)
        return True

    def create(self):
        name = form(self, "New collection", [("name", "Name", "", None)], nonempty_name, submit="Create")
        if not name:
            return None
        cid = ident()
        if self.commit([*self.store.collections, {"id": cid, "name": name, "requests": []}], "c:" + cid):
            return cid
        return None

    def collection_menu(self, event=None):
        if event:
            item = self.tree.identify_row(event.y)
            if item:
                self.tree.selection_set(item)
        cid, rid = self.selection()
        menu = tk.Menu(self, tearoff=False, bg=self.app.colors["panel"], fg=self.app.colors["text"],
                       activebackground=self.app.colors["selected"], activeforeground=self.app.colors["text"])
        menu.add_command(label="New collection", command=self.create)
        if rid:
            menu.add_command(label="Open / edit request", command=self.open_saved)
            menu.add_command(label="Rename request", command=self.rename)
            menu.add_command(label="Duplicate request", command=self.duplicate)
            menu.add_command(label="Move to collection", command=self.move)
        elif cid:
            menu.add_command(label="Rename collection", command=self.rename)
        if cid:
            menu.add_command(label="Delete selected", command=self.delete)
        menu.add_separator()
        menu.add_command(label="Export selected collection", command=self.export_file)
        x = event.x_root if event else self.winfo_rootx() + 14
        y = event.y_root if event else self.tree.winfo_rooty() + 22
        menu.tk_popup(x, y)

    def open_saved(self):
        cid, rid = self.selection()
        _, request = self.lookup(cid, rid)
        if request:
            self.app.load_request(request["config"], request["name"], (cid, rid))

    def rename(self):
        cid, rid = self.selection()
        values = deepcopy(self.store.collections)
        collection, request = self.lookup(cid, rid, values)
        selected = request or collection
        if not selected:
            return
        name = form(self, "Rename", [("name", "Name", selected["name"], None)], nonempty_name)
        if name:
            selected["name"] = name
            if self.commit(values) and request and self.app.request.saved == (cid, rid):
                self.app.request.title.set(name)

    def duplicate(self):
        cid, rid = self.selection()
        values = deepcopy(self.store.collections)
        collection, request = self.lookup(cid, rid, values)
        if request:
            duplicate = {**request, "id": ident(), "name": request["name"][:92] + " (copy)"}
            collection["requests"].append(duplicate)
            self.commit(values, "r:" + duplicate["id"])

    def choices(self, *, exclude=None):
        return {f"{index + 1}. {row['name']}": row["id"] for index, row in enumerate(self.store.collections)
                if row["id"] != exclude}

    def move(self):
        cid, rid = self.selection()
        choices = self.choices(exclude=cid)
        if not rid or not choices:
            self.app.set_status("Create another collection before moving a request.")
            return
        selected = form(self, "Move saved request", [("collection", "Destination", next(iter(choices)), tuple(choices))],
                        submit="Move")
        if selected:
            values = deepcopy(self.store.collections)
            collection, request = self.lookup(cid, rid, values)
            target = choices[selected["collection"]]
            destination, _ = self.lookup(target, data=values)
            collection["requests"].remove(request)
            destination["requests"].append(request)
            if self.commit(values, "r:" + rid) and self.app.request.saved == (cid, rid):
                self.app.request.saved = (target, rid)

    def delete(self):
        cid, rid = self.selection()
        values = deepcopy(self.store.collections)
        collection, request = self.lookup(cid, rid, values)
        selected = request or collection
        if not selected or not messagebox.askyesno("Delete saved item", f"Delete {selected['name']}?", parent=self):
            return
        if request:
            collection["requests"].remove(request)
        else:
            values.remove(collection)
        if self.commit(values):
            opened = self.app.request.saved
            if opened and opened[0] == cid and (not rid or opened[1] == rid):
                self.app.request.saved = None
                self.app.request.title.set("Unsaved request")

    def save(self, config, current=None):
        if current:
            values = deepcopy(self.store.collections)
            _, request = self.lookup(*current, data=values)
            if request:
                request["config"] = collection_config(config)
                if self.commit(values, "r:" + request["id"]):
                    self.app.set_status(f"Saved {request['name']}. Authentication values were omitted.")
                return
        if not self.store.collections and self.create() is None:
            return
        choices = self.choices()
        cid, _ = self.selection()
        choice = next((label for label, key in choices.items() if key == cid), next(iter(choices)))

        def validate(values):
            return nonempty_name(values), choices[values["collection"]]

        selection = form(self, "Save request to collection", [
            ("name", "Request name", "", None), ("collection", "Collection", choice, tuple(choices)),
        ], validate)
        if selection:
            name, cid = selection
            values = deepcopy(self.store.collections)
            collection, _ = self.lookup(cid, data=values)
            rid = ident()
            collection["requests"].append({"id": rid, "name": name, "config": collection_config(config)})
            if self.commit(values, "r:" + rid):
                self.app.request.saved = (cid, rid)
                self.app.request.title.set(name)
                self.app.set_status("Request saved. Authentication values were omitted.")

    def load_demo(self):
        if not any(row["id"] == "local-demo" for row in self.store.collections):
            self.commit([*self.store.collections, demo_collection()], "c:local-demo")
        if self.tree.exists("c:local-demo"):
            self.tabs.select(0)
            self.tree.item("c:local-demo", open=True)
            self.tree.selection_set("c:local-demo")
            self.tree.see("c:local-demo")
            self.app.set_status("Demo Student API collection is ready.")

    def import_file(self):
        path = filedialog.askopenfilename(parent=self, title="Import APIProbe collections", filetypes=[("JSON", "*.json")])
        if path:
            try:
                count = self.store.import_collections(path)
            except ProbeError as error:
                self.app.show_error(error)
            else:
                self.refresh_collections()
                self.app.set_status(f"Imported {count} collections.")

    def export_file(self):
        cid, _ = self.selection()
        path = filedialog.asksaveasfilename(parent=self, title="Export collection" if cid else "Export all collections",
                                            defaultextension=".json", initialfile="collections.json")
        if path:
            self.app.perform_export(lambda: self.store.export_collection(path, cid), "Collections exported.")

    def history_options(self):
        def validate(values):
            result = values.copy()
            try:
                for key in ("start", "end"):
                    result[key] = date.fromisoformat(values[key].strip()) if values[key].strip() else ""
            except ValueError as error:
                raise InputError("Enter dates using YYYY-MM-DD.") from error
            if result["start"] and result["end"] and result["start"] > result["end"]:
                raise InputError("The start date must be before or equal to the end date.")
            return result

        values = form(self, "History filters", [
            ("start", "From (UTC date)", str(self.options["start"]), None),
            ("end", "To (UTC date)", str(self.options["end"]), None),
            ("sort", "Sort by", self.options["sort"], ("Newest first", "Oldest first", "Slowest first")),
        ], validate, submit="Apply")
        if values is not None:
            self.options = values
            self.refresh_history()

    def refresh_history(self):
        self.refresh_token = None
        selected = (self.history.selection() or [None])[0]
        frame = history_frame(self.store.history)
        sort = self.options["sort"]
        try:
            self.filtered = filter_history(frame, method=self.method.get(), search=self.search.get().strip(),
                                           status=self.status.get(), start=self.options["start"], end=self.options["end"])
        except (ValueError, OverflowError):
            self.filtered = history_frame([])
        self.filtered = self.filtered.sort_values("elapsed_ms" if sort == "Slowest first" else "timestamp",
                                                  ascending=sort == "Oldest first", kind="stable")
        clear_tree(self.history)
        for row in self.filtered.itertuples(index=False):
            from urllib.parse import urlsplit
            path = urlsplit(row.url).path if row.url else ""
            title = path if path and path != "/" else (row.url or "Invalid URL")
            status = str(row.status) if isinstance(row.status, int) else ("—" if str(row.status) == "<NA>" else str(row.status))
            self.history.insert("", "end", iid=row.id, values=(status, f"{row.method}  {title}"), tags=(row.outcome,))
        if selected and self.history.exists(selected):
            self.history.selection_set(selected)
        self.history_hint.configure(text=f"{len(self.filtered)} of {len(frame)} requests" if len(frame) else "No requests yet")

    def selected_history(self):
        selected = self.history.selection()
        return next((row for row in self.store.history if selected and row["id"] == selected[0]), None)

    def restore_history(self):
        row = self.selected_history()
        if row:
            self.app.load_request(row["config"], "Restored request")
            self.app.set_status("Restored request metadata. Re-enter any body or credentials.")

    def history_menu(self, event=None):
        if event:
            selected = self.history.identify_row(event.y)
            if selected:
                self.history.selection_set(selected)
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Delete selected record", command=self.delete_history)
        menu.add_command(label="Clear all history", command=lambda: self.delete_history(all_rows=True))
        menu.add_separator()
        menu.add_command(label="Export filtered CSV", command=lambda: self.export_history("csv"))
        menu.add_command(label="Export filtered JSON", command=lambda: self.export_history("json"))
        menu.tk_popup(event.x_root if event else self.winfo_rootx() + 14,
                      event.y_root if event else self.history.winfo_rooty() + 25)

    def delete_history(self, *, all_rows=False):
        selected = self.selected_history()
        if all_rows:
            if not self.store.history or not messagebox.askyesno("Clear history", "Delete all request history?", parent=self):
                return
            values = []
        elif selected:
            values = [row for row in self.store.history if row["id"] != selected["id"]]
        else:
            return
        try:
            self.store.commit("history", values)
        except ProbeError as error:
            self.app.show_error(error)
        else:
            self.refresh_history()
            self.app.analytics.invalidate()

    def export_history(self, kind, *, unfiltered=False):
        path = filedialog.asksaveasfilename(parent=self, title="Export filtered history",
                                            defaultextension="." + kind, initialfile="history." + kind)
        if path:
            self.refresh_history()
            indexed = {row["id"]: row for row in self.store.history}
            rows = history_frame(self.store.history) if unfiltered else self.filtered
            self.app.perform_export(
                lambda: export_csv(path, rows) if kind == "csv" else write_json(
                    path, [indexed[key] for key in rows["id"]]),
                "History exported.",
            )
