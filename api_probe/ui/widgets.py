"""Small reusable widgets and dialogs."""

import tkinter as tk
from tkinter import ttk

from api_probe.core.http import SENSITIVE
from .theme import MONO
from api_probe.core.validation import InputError


def stretch(widget, row=0, column=0):
    widget.rowconfigure(row, weight=1)
    widget.columnconfigure(column, weight=1)


def buttons(parent, specs):
    widgets = []
    for index, (label, action, style) in enumerate(specs):
        sizing = {"width": 0} if style == "Compact.TButton" else {}
        button = ttk.Button(parent, text=label, command=action, style=style, **sizing)
        button.grid(row=0, column=index, padx=(0 if index == 0 else 6, 0))
        widgets.append(button)
    return widgets


class AdaptiveScrollbar(ttk.Scrollbar):
    def set(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            self.grid_remove()
        else:
            self.grid()
        super().set(first, last)


def tree_table(parent, columns, *, hierarchy=False, height=6):
    frame = ttk.Frame(parent, style="Panel.TFrame")
    stretch(frame)
    keys = [entry[0] for entry in columns]
    tree = ttk.Treeview(frame, columns=keys, show="tree headings" if hierarchy and keys else
                        ("tree" if hierarchy else "headings"), height=height, selectmode="browse")
    if hierarchy:
        tree.column("#0", minwidth=120, width=165, stretch=True)
    for col, title, width, expands in columns:
        tree.heading(col, text=title, anchor="w")
        tree.column(col, width=width, minwidth=min(width, 65), stretch=expands)
    vertical = AdaptiveScrollbar(frame, orient="vertical", command=tree.yview)
    horizontal = AdaptiveScrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    return frame, tree


def text_editor(parent, colors, *, height=5, wrap="none"):
    frame = ttk.Frame(parent, style="Panel.TFrame")
    stretch(frame)
    editor = tk.Text(frame, height=height, width=1, wrap=wrap, undo=True, font=(MONO, 10),
                     padx=12, pady=9, highlightthickness=0, borderwidth=0)
    color_text(editor, colors)
    editor.grid(row=0, column=0, sticky="nsew")
    scroll = AdaptiveScrollbar(frame, orient="vertical", command=editor.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    editor.configure(yscrollcommand=scroll.set)
    if wrap == "none":
        horizontal = AdaptiveScrollbar(frame, orient="horizontal", command=editor.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        editor.configure(xscrollcommand=horizontal.set)
    return frame, editor


def color_text(editor, colors):
    editor.configure(bg=colors["field"], fg=colors["text"], insertbackground=colors["text"],
                     selectbackground=colors["selected"], selectforeground=colors["text"])


def replace_text(editor, value, *, readonly=False):
    editor.configure(state="normal")
    editor.delete("1.0", "end")
    editor.insert("1.0", value)
    if readonly:
        editor.configure(state="disabled")


def clear_tree(tree):
    tree.delete(*tree.get_children())


def section(parent, title, subtitle):
    panel = ttk.Frame(parent)
    ttk.Label(panel, text=title, style="Title.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(panel, text=subtitle, style="Quiet.TLabel").grid(row=1, column=0, sticky="w", pady=(3, 0))
    return panel


def form(parent, title, specs, validate=None, *, submit="Save"):
    """Read a compact form with editable text, choices and boolean fields."""
    window = tk.Toplevel(parent)
    window.title(title)
    window.transient(parent.winfo_toplevel())
    window.resizable(True, False)
    window.columnconfigure(0, weight=1)
    frame = ttk.Frame(window, padding=18)
    frame.grid(sticky="nsew")
    frame.columnconfigure(1, weight=1)
    fields, entries = {}, []
    answer = None
    for row, (key, label, initial, options) in enumerate(specs):
        if isinstance(initial, bool):
            variable = tk.BooleanVar(window, value=initial)
            widget = ttk.Checkbutton(frame, text=label, variable=variable)
            widget.grid(row=row, column=1, sticky="w", pady=4)
        else:
            variable = tk.StringVar(window, value=initial)
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=4)
            if isinstance(options, (list, tuple)):
                widget = ttk.Combobox(frame, textvariable=variable, values=options, state="readonly", width=31)
            else:
                widget = ttk.Entry(frame, textvariable=variable, width=34, show="*" if options == "secret" else "")
            widget.grid(row=row, column=1, sticky="ew", pady=4)
        fields[key] = variable
        entries.append(widget)
    error_text = tk.StringVar(window)
    ttk.Label(frame, textvariable=error_text, style="red.TLabel", wraplength=430).grid(
        row=len(specs), column=0, columnspan=2, sticky="w", pady=(5, 0))

    def confirm(event=None):
        nonlocal answer
        values = {key: variable.get() for key, variable in fields.items()}
        try:
            answer = validate(values) if validate else values
        except InputError as error:
            error_text.set(str(error))
            return
        window.destroy()

    actions = ttk.Frame(frame)
    actions.grid(row=len(specs) + 1, column=0, columnspan=2, sticky="e", pady=(10, 0))
    buttons(actions, [("Cancel", window.destroy, "TButton"), (submit, confirm, "Accent.TButton")])
    window.bind("<Escape>", lambda _: window.destroy())
    window.bind("<Return>", confirm)
    window.update_idletasks()
    root = parent.winfo_toplevel()
    x = max(0, root.winfo_rootx() + (root.winfo_width() - window.winfo_reqwidth()) // 2)
    y = max(0, root.winfo_rooty() + (root.winfo_height() - window.winfo_reqheight()) // 2)
    window.geometry(f"+{x}+{y}")
    window.grab_set()
    if entries:
        entries[0].focus_set()
    parent.wait_window(window)
    return answer


def nonempty_name(values):
    name = values["name"].strip()
    if not 1 <= len(name) <= 100:
        raise InputError("Enter a name with 1–100 characters.")
    return name


class RowEditor(ttk.Frame):
    def __init__(self, parent, label, presets=()):
        super().__init__(parent, style="Panel.TFrame", padding=(9, 8))
        self.label, self.presets = label, presets
        self.rows = []
        stretch(self, row=1)
        actions = ttk.Frame(self, style="Panel.TFrame")
        actions.grid(row=0, column=0, sticky="w", pady=(0, 6))
        buttons(actions, [("Add", self.add, "Compact.TButton"), ("Edit", self.edit, "Compact.TButton"),
                          ("Toggle", self.toggle, "Compact.TButton"), ("Remove", self.remove, "Compact.TButton")])
        if presets:
            ttk.Button(actions, text="Preset", command=self.preset, style="Compact.TButton").grid(
                row=0, column=4, padx=(6, 0))
        panel, self.tree = tree_table(self, (
            ("enabled", "On", 52, False), ("key", "Key", 150, True), ("value", "Value", 190, True),
        ), height=3)
        panel.grid(row=1, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", lambda _: self.edit())
        self.tree.bind("<Delete>", lambda _: self.remove())

    def load(self, rows):
        self.rows = [row.copy() for row in rows]
        self.refresh()

    def refresh(self, index=None):
        clear_tree(self.tree)
        for number, row in enumerate(self.rows):
            value = row["value"]
            if value and SENSITIVE.search(row["key"]):
                value = "••••••••"
            self.tree.insert("", "end", iid=str(number),
                             values=("Yes" if row["enabled"] else "No", row["key"], value))
        if index is not None and 0 <= index < len(self.rows):
            self.tree.selection_set(str(index))
            self.tree.see(str(index))

    def selected(self):
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def edit_row(self, index=None, initial=None):
        if index is None and len(self.rows) >= 200:
            from tkinter import messagebox
            messagebox.showinfo(self.label, "This table can hold up to 200 rows.", parent=self)
            return
        current = initial or (self.rows[index] if index is not None else {"key": "", "value": "", "enabled": True})

        def validate(row):
            if not row["key"].strip():
                raise InputError("Enter a key.")
            return row

        row = form(self, self.label, [
            ("key", "Key", current["key"], None),
            ("value", "Value", current["value"], "secret" if SENSITIVE.search(current["key"]) else None),
            ("enabled", "Enabled", current["enabled"], None),
        ], validate)
        if row is not None:
            if index is None:
                index = len(self.rows)
                self.rows.append(row)
            else:
                self.rows[index] = row
            self.refresh(index)

    def add(self):
        self.edit_row()

    def edit(self):
        index = self.selected()
        if index is not None:
            self.edit_row(index)

    def toggle(self):
        index = self.selected()
        if index is not None:
            self.rows[index]["enabled"] = not self.rows[index]["enabled"]
            self.refresh(index)

    def remove(self):
        index = self.selected()
        if index is not None:
            del self.rows[index]
            self.refresh(min(index, len(self.rows) - 1))

    def preset(self):
        choices = dict(self.presets)
        selected = form(self, "Header preset", [("preset", "Header", next(iter(choices)), tuple(choices))],
                        submit="Use preset")
        if selected:
            key = selected["preset"]
            self.edit_row(initial={"key": key, "value": choices[key], "enabled": True})


PRESETS = (("Content-Type", "application/json"), ("Accept", "application/json"),
           ("Authorization", "Bearer {{api_token}}"), ("User-Agent", "APIProbe/1.0"))
