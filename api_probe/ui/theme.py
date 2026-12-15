"""A shared visual system built with native Tk and ttk widgets."""

from tkinter import ttk

DARK = {
    "bg": "#0F141D", "rail": "#141B26", "panel": "#182230", "field": "#101823", "border": "#2B394C",
    "text": "#EAF0F8", "muted": "#A1B1C6", "subtle": "#7187A2", "accent": "#68E4C0",
    "ink": "#0D241F", "hover": "#24364B", "selected": "#254538", "green": "#72E5AE",
    "blue": "#85B8FF", "orange": "#FFBF80", "red": "#FF9293", "purple": "#C4ABFF",
}
LIGHT = {
    "bg": "#EEF3F7", "rail": "#F7FAFC", "panel": "#FFFFFF", "field": "#F2F6FA", "border": "#CBD7E2",
    "text": "#172C40", "muted": "#485D72", "subtle": "#566C81", "accent": "#14795E",
    "ink": "#FFFFFF", "hover": "#E1EBF2", "selected": "#D9EFE7", "green": "#176747",
    "blue": "#205EA9", "orange": "#89420E", "red": "#AB3342", "purple": "#6744A9",
}
METHOD_COLORS = {"GET": "green", "POST": "blue", "PUT": "orange", "PATCH": "purple",
                 "DELETE": "red", "HEAD": "muted", "OPTIONS": "blue"}
UI = "Segoe UI"
MONO = "Consolas"


def apply(root, name):
    colors = DARK if name == "Dark" else LIGHT
    s = ttk.Style(root)
    s.theme_use("clam")
    root.configure(bg=colors["bg"])
    s.configure(".", background=colors["bg"], foreground=colors["text"], bordercolor=colors["border"],
                lightcolor=colors["border"], darkcolor=colors["border"], font=(UI, 10),
                troughcolor=colors["field"], selectbackground=colors["selected"], selectforeground=colors["text"])
    for area, key in (("Rail", "rail"), ("Panel", "panel"), ("Field", "field"), ("Line", "border")):
        s.configure(f"{area}.TFrame", background=colors[key])
        s.configure(f"{area}.TLabel", background=colors[key])
        s.configure(f"{area}.TCheckbutton", background=colors[key])
    for area, key in (("", "bg"), ("Panel.", "panel"), ("Rail.", "rail"), ("Field.", "field")):
        for role, font, color in (
            ("Title", (UI, 24, "bold"), "text"), ("Heading", (UI, 13, "bold"), "text"),
            ("Strong", (UI, 10, "bold"), "text"), ("Quiet", (UI, 9), "muted"),
            ("Code", (MONO, 10), "text"), ("Value", (UI, 17, "bold"), "text"),
        ):
            s.configure(f"{area}{role}.TLabel", background=colors[key], foreground=colors[color], font=font)
        for color in ("green", "blue", "orange", "red", "purple", "muted", "accent"):
            s.configure(f"{area}{color}.TLabel", background=colors[key], foreground=colors[color],
                        font=(UI, 10, "bold"))
    s.configure("Brand.TLabel", font=(UI, 15, "bold"), background=colors["rail"])
    s.configure("Mark.TLabel", font=(MONO, 14, "bold"), foreground=colors["ink"],
                background=colors["accent"], padding=(9, 4))
    s.configure("TButton", padding=(12, 7), relief="flat", background=colors["panel"], focusthickness=1)
    s.map("TButton", background=[("active", colors["hover"])], foreground=[("disabled", colors["subtle"])])
    s.configure("Accent.TButton", background=colors["accent"], foreground=colors["ink"], font=(UI, 10, "bold"),
                bordercolor=colors["accent"], lightcolor=colors["accent"], darkcolor=colors["accent"])
    s.map("Accent.TButton", background=[("active", colors["green"]), ("disabled", colors["hover"])],
          foreground=[("disabled", colors["subtle"])])
    for name, color in (("Nav", "rail"), ("ActiveNav", "selected")):
        s.configure(f"{name}.TButton", background=colors[color], padding=(13, 9), borderwidth=0,
                    foreground=colors["accent"] if name == "ActiveNav" else colors["muted"],
                    font=(UI, 10, "bold") if name == "ActiveNav" else (UI, 10))
    s.configure("Compact.TButton", padding=(8, 4))
    s.configure("Danger.TButton", foreground=colors["red"])
    s.configure("TEntry", fieldbackground=colors["field"], foreground=colors["text"],
                insertcolor=colors["text"], padding=(8, 6), relief="flat")
    s.configure("URL.TEntry", font=(MONO, 11), padding=(11, 10))
    s.configure("TCombobox", fieldbackground=colors["field"], background=colors["panel"],
                foreground=colors["text"], arrowcolor=colors["muted"], padding=(7, 5))
    s.map("TCombobox", fieldbackground=[("readonly", colors["field"])],
          selectbackground=[("readonly", colors["field"])], selectforeground=[("readonly", colors["text"])])
    for method, color in METHOD_COLORS.items():
        style = f"{method}.TCombobox"
        s.configure(style, foreground=colors[color], font=(MONO, 11, "bold"), padding=(10, 8))
        s.map(style, foreground=[("readonly", colors[color])],
              selectforeground=[("readonly", colors[color])])
    for option, value in (
        ("background", colors["panel"]), ("foreground", colors["text"]),
        ("selectBackground", colors["selected"]), ("selectForeground", colors["text"]),
        ("font", (UI, 10)),
    ):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    s.configure("TNotebook", background=colors["bg"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    s.configure("TNotebook.Tab", padding=(12, 7), background=colors["bg"], foreground=colors["muted"],
                borderwidth=0)
    s.map("TNotebook.Tab", background=[("selected", colors["panel"]), ("active", colors["hover"])],
          foreground=[("selected", colors["accent"])], expand=[("selected", (0, 0, 0, 0))])
    s.configure("Treeview", background=colors["field"], fieldbackground=colors["field"], rowheight=29,
                borderwidth=0, foreground=colors["text"])
    s.configure("Treeview.Heading", background=colors["panel"], foreground=colors["muted"], relief="flat",
                padding=(7, 5), font=(UI, 9, "bold"))
    s.map("Treeview", background=[("selected", colors["selected"])],
          foreground=[("selected", colors["text"])])
    for widget in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(widget, background=colors["border"], arrowcolor=colors["muted"], borderwidth=0,
                    gripcount=0, arrowsize=12)
    s.configure("Horizontal.TProgressbar", background=colors["accent"], borderwidth=0, thickness=6)
    s.configure("TPanedwindow", background=colors["border"])
    s.configure("Sash", sashthickness=5)
    s.configure("TSeparator", background=colors["border"])
    return colors
