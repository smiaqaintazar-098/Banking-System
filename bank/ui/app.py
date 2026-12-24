"""The main window: sign-in screens, then a sidebar with pages."""

import tkinter as tk
from tkinter import messagebox, ttk

from ..database import Database
from ..errors import DatabaseUnavailable, ValidationError
from ..models import ADMIN
from ..services import Bank
from .admin_pages import ADMIN_PAGES
from .customer_pages import CUSTOMER_PAGES
from .widgets import FONT, NAVY, Form, apply_style, button, safely

BANK_NAME = "Bank Management System"


class App(tk.Tk):
    def __init__(self, bank: Bank):
        super().__init__()
        self.bank, self.user = bank, None
        self.title(BANK_NAME)
        self.geometry("1140x690")
        self.minsize(1100, 680)
        apply_style(self)
        self.start()

    def _clear(self):
        self.unbind("<Return>")
        for child in self.winfo_children():
            child.destroy()

    # ----- before sign-in -----

    def start(self):
        self.user = None
        if self.bank.auth.needs_first_admin():
            self.first_admin_screen()
        else:
            self.login_screen()

    def _entry_card(self, title, text) -> tuple[ttk.Frame, Form]:
        self._clear()
        tk.Label(self, text=BANK_NAME, bg=NAVY, fg="white", pady=12,
                 font=(FONT, 15, "bold")).pack(fill="x")
        card = ttk.Frame(self, style="Card.TFrame", padding=(28, 16))
        card.place(relx=0.5, rely=0.54, anchor="center")
        ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(card, text=text, style="CardMuted.TLabel").pack(anchor="w", pady=(4, 6))
        form = Form(card, "Card.TFrame")
        form.pack(fill="x")
        return card, form

    def _submit(self, card, text, action):
        button(card, text, action, "Primary.TButton").pack(fill="x", pady=(18, 6))
        self.bind("<Return>", safely(action))

    def login_screen(self):
        card, form = self._entry_card("Sign in", "For customers and bank staff")
        form.entry("username", "Username").focus()
        form.entry("password", "Password", secret=True)

        def login():
            self.user = self.bank.auth.login(form["username"], form["password"])
            self.main_screen()

        self._submit(card, "Sign in", login)
        button(card, "New customer? Register", self.register_screen, "Link.TButton").pack(fill="x")

    def register_screen(self):
        card, form = self._entry_card("Register", "Create your customer login")
        form.entry("name", "Full name").focus()
        form.entry("cnic", "CNIC (13 digits)")
        form.entry("phone", "Phone (03001234567)")
        form.entry("address", "Address")
        form.entry("username", "Username")
        form.entry("password", "Password (at least 8 characters)", secret=True)
        form.entry("again", "Password again", secret=True)

        def register():
            _same_passwords(form)
            self.bank.auth.register_customer(
                form["username"], form["name"], form["password"],
                form["cnic"], form["phone"], form["address"],
            )
            messagebox.showinfo("Registered", "You can sign in now.")
            self.login_screen()

        self._submit(card, "Register", register)
        button(card, "Back to sign in", self.login_screen, "Link.TButton").pack(fill="x")

    def first_admin_screen(self):
        card, form = self._entry_card(
            "Welcome", "First start: create the bank administrator"
        )
        form.entry("name", "Full name").focus()
        form.entry("username", "Username")
        form.entry("password", "Password (at least 8 characters)", secret=True)
        form.entry("again", "Password again", secret=True)

        def create():
            _same_passwords(form)
            self.user = self.bank.auth.create_first_admin(
                form["username"], form["name"], form["password"]
            )
            self.main_screen()

        self._submit(card, "Create administrator", create)

    # ----- after sign-in -----

    def main_screen(self):
        self._clear()
        side = tk.Frame(self, bg=NAVY, width=210)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text=self.user.full_name, bg=NAVY, fg="white", wraplength=175,
                 justify="left", font=(FONT, 12, "bold")).pack(anchor="w", padx=18, pady=(22, 0))
        tk.Label(side, text="Administrator" if self.user.role == ADMIN else "Customer",
                 bg=NAVY, fg="#b9cad6", font=(FONT, 9)).pack(anchor="w", padx=18, pady=(0, 16))
        pages = ADMIN_PAGES if self.user.role == ADMIN else CUSTOMER_PAGES
        self.nav = {}
        for page in pages:
            self.nav[page] = button(side, page.title, lambda p=page: self.show(p), "Nav.TButton")
            self.nav[page].pack(fill="x")
        button(side, "Sign out", self.start, "Nav.TButton").pack(side="bottom", fill="x", pady=12)
        self.content = ttk.Frame(self)
        self.content.pack(side="left", fill="both", expand=True)
        self.show(pages[0])

    def show(self, page_class):
        for page, item in self.nav.items():
            item.configure(style="NavOn.TButton" if page is page_class else "Nav.TButton")
        for child in self.content.winfo_children():
            child.destroy()
        self.page = page_class(self.content, self)
        self.page.pack(fill="both", expand=True)


def _same_passwords(form):
    if form["password"] != form["again"]:
        raise ValidationError("The two passwords are not the same.")


def run() -> None:
    try:
        database = Database()
    except DatabaseUnavailable as error:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Database problem", str(error))
        root.destroy()
        return
    try:
        App(Bank(database)).mainloop()
    finally:
        database.close()
