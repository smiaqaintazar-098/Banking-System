"""Shared look and reusable widgets."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from ..errors import BankError

NAVY, NAVY_LIGHT, GREEN = "#12324a", "#1f4c6b", "#0f766e"
PAGE, CARD, INK, MUTED, LINE = "#f3f6f8", "#ffffff", "#1c2b36", "#5b6b77", "#d5dde3"
FONT = "Segoe UI"


def apply_style(root: tk.Tk) -> None:
    root.configure(bg=PAGE)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=PAGE, foreground=INK)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Card.TLabel", background=CARD)
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED)
    style.configure("Figure.TLabel", background=CARD, font=(FONT, 15, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Title.TLabel", font=(FONT, 18, "bold"))
    style.configure("Heading.TLabel", font=(FONT, 12, "bold"))
    style.configure("CardTitle.TLabel", background=CARD, font=(FONT, 18, "bold"))
    style.configure("TButton", padding=(12, 6), background="#e4eaee", borderwidth=0)
    style.map("TButton", background=[("active", LINE)])
    style.configure("Primary.TButton", background=GREEN, foreground="white")
    style.map("Primary.TButton", background=[("active", "#0b5e58")])
    style.configure("Link.TButton", background=CARD, foreground=GREEN)
    style.map("Link.TButton", background=[("active", PAGE)])
    style.configure("Nav.TButton", background=NAVY, foreground="white", anchor="w",
                    padding=(18, 10))
    style.map("Nav.TButton", background=[("active", NAVY_LIGHT)])
    style.configure("NavOn.TButton", background=NAVY_LIGHT, foreground="white", anchor="w",
                    padding=(18, 10), font=(FONT, 10, "bold"))
    style.map("NavOn.TButton", background=[("active", NAVY_LIGHT)])
    style.configure("TEntry", padding=5, fieldbackground="white")
    style.configure("TCombobox", padding=5)
    style.map("TCombobox", fieldbackground=[("readonly", "white")],
              selectbackground=[("readonly", "white")], selectforeground=[("readonly", INK)])
    style.configure("Treeview", rowheight=28, background=CARD, fieldbackground=CARD,
                    borderwidth=0)
    style.configure("Treeview.Heading", font=(FONT, 9, "bold"), background="#e4eaee",
                    padding=6, relief="flat")
    style.map("Treeview", background=[("selected", "#cfe8e5")], foreground=[("selected", INK)])


def safely(action):
    """Wrap a button action so that expected errors show as a message."""

    def run(*_):
        try:
            action()
        except BankError as error:
            messagebox.showwarning("Please check", str(error))
        except sqlite3.Error as error:
            messagebox.showerror("Database problem", f"The change was not saved.\n\n{error}")

    return run


def button(parent, text, action, style="TButton") -> ttk.Button:
    return ttk.Button(parent, text=text, command=safely(action), style=style)


def local_time(moment) -> str:
    return moment.astimezone().strftime("%d %b %Y, %I:%M %p")


class Table(ttk.Frame):
    """A scrolling table. `columns` is a list of (title, width, alignment)."""

    def __init__(self, parent, columns, height=10):
        super().__init__(parent)
        names = [title for title, _, _ in columns]
        self.tree = ttk.Treeview(self, columns=names, show="headings", height=height,
                                 selectmode="browse")
        for title, width, align in columns:
            self.tree.heading(title, text=title, anchor=align)
            self.tree.column(title, width=width, minwidth=50, anchor=align)
        bar = ttk.Scrollbar(self, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

    def fill(self, rows) -> None:
        """`rows` is a list of (id, values)."""
        self.tree.delete(*self.tree.get_children())
        for row_id, values in rows:
            self.tree.insert("", "end", iid=str(row_id), values=values)

    def selected(self) -> str:
        chosen = self.tree.selection()
        if not chosen:
            raise BankError("Select a row in the table first.")
        return chosen[0]


class Form(ttk.Frame):
    """Labelled inputs in a column. Read them with form["name"]."""

    def __init__(self, parent, style="TFrame"):
        super().__init__(parent, style=style)
        self.label_style = "Card.TLabel" if style == "Card.TFrame" else "TLabel"
        self.inputs = {}

    def _add(self, name, label, widget):
        ttk.Label(self, text=label, style=self.label_style).pack(anchor="w", pady=(5, 1))
        widget.pack(fill="x")
        self.inputs[name] = widget
        return widget

    def entry(self, name, label, secret=False, width=34):
        return self._add(name, label, ttk.Entry(self, width=width, show="•" if secret else ""))

    def choice(self, name, label, options, width=32):
        box = ttk.Combobox(self, values=options, state="readonly", width=width)
        if options:
            box.current(0)
        return self._add(name, label, box)

    def __getitem__(self, name) -> str:
        return self.inputs[name].get()

    def clear(self) -> None:
        for widget in self.inputs.values():
            if not isinstance(widget, ttk.Combobox):
                widget.delete(0, "end")


class Page(ttk.Frame):
    """Base class of every screen inside the main window."""

    title = ""

    def __init__(self, parent, app):
        super().__init__(parent, padding=24)
        self.app, self.bank, self.user = app, app.bank, app.user
        ttk.Label(self, text=self.title, style="Title.TLabel").pack(anchor="w", pady=(0, 14))
        self.build()

    def build(self) -> None:
        raise NotImplementedError

    def heading(self, text) -> None:
        ttk.Label(self, text=text, style="Heading.TLabel").pack(anchor="w", pady=(16, 6))

    def cards(self, figures) -> ttk.Frame:
        """A row of boxes. `figures` is a list of (label, value)."""
        row = ttk.Frame(self)
        row.pack(fill="x")
        for index, (label, value) in enumerate(figures):
            card = ttk.Frame(row, style="Card.TFrame", padding=14)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 10))
            row.columnconfigure(index, weight=1)
            ttk.Label(card, text=label, style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(card, text=value, style="Figure.TLabel").pack(anchor="w", pady=(4, 0))
        return row
