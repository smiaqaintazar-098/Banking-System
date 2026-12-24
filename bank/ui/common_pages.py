"""Pages that both customers and administrators use."""

import csv
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from ..errors import ValidationError
from ..validation import format_money
from .widgets import Form, Page, Table, button, local_time


def read_date(text: str):
    if not text.strip():
        return None
    try:
        return datetime.strptime(text.strip(), "%d-%m-%Y").date()
    except ValueError:
        raise ValidationError("Write dates as day-month-year, for example 25-12-2026.") from None


def csv_safe(value) -> str:
    """Stop Excel from running a note such as =1+1 as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


class StatementPanel(ttk.Frame):
    """Filter, table and CSV export for one account."""

    def __init__(self, parent, page):
        super().__init__(parent)
        self.bank, self.user = page.bank, page.user
        self.number, self.entries = "", []
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        self.dates = {}
        for name in ("From", "To"):
            ttk.Label(bar, text=f"{name} (dd-mm-yyyy)").pack(side="left", padx=(0, 6))
            self.dates[name] = ttk.Entry(bar, width=12)
            self.dates[name].pack(side="left", padx=(0, 12))
        button(bar, "Show", self.refresh).pack(side="left")
        button(bar, "Save as CSV", self.export).pack(side="right")
        self.table = Table(self, [
            ("Date", 175, "w"), ("Reference", 105, "w"), ("Type", 115, "w"),
            ("Other account", 105, "w"), ("Note", 115, "w"),
            ("Amount", 120, "e"), ("Balance", 125, "e"),
        ], height=5)
        self.table.pack(fill="both", expand=True)

    def show(self, number: str) -> None:
        self.number = number
        self.refresh()

    def refresh(self) -> None:
        if not self.number:
            return
        self.entries = self.bank.accounts.statement(
            self.user, self.number,
            read_date(self.dates["From"].get()), read_date(self.dates["To"].get()),
        )
        self.table.fill([
            (e["id"], (local_time(e["at"]), e["ref"], e["kind"], e["other_account"] or "", e["note"],
                        format_money(e["amount"]), format_money(e["balance_after"])))
            for e in self.entries
        ])

    def export(self) -> None:
        if not self.entries:
            raise ValidationError("There are no transactions to save.")
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile=f"statement_{self.number}.csv",
            filetypes=[("CSV file", "*.csv")],
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow(
                    ["Date", "Reference", "Type", "Other account", "Note", "Amount", "Balance"]
                )
                for e in self.entries:
                    writer.writerow([
                        local_time(e["at"]), e["ref"], e["kind"], e["other_account"] or "",
                        csv_safe(e["note"]), f"{e['amount'] / 100:.2f}",
                        f"{e['balance_after'] / 100:.2f}",
                    ])
        except OSError as error:
            raise ValidationError(f"The file could not be saved.\n\n{error}") from error
        messagebox.showinfo("Saved", f"Statement saved to\n{path}")


class ProfilePage(Page):
    title = "My profile"

    def build(self):
        user = self.user
        for label, value in (
            ("Name", user.full_name), ("Username", user.username), ("CNIC", user.cnic),
            ("Phone", user.phone), ("Address", user.address),
        ):
            if value:
                ttk.Label(self, text=f"{label}:  {value}").pack(anchor="w", pady=2)
        self.heading("Change password")
        self.form = Form(self)
        self.form.entry("current", "Current password", secret=True)
        self.form.entry("new", "New password (at least 8 characters)", secret=True)
        self.form.entry("again", "New password again", secret=True)
        self.form.pack(anchor="w")
        button(self, "Change password", self.save, "Primary.TButton").pack(anchor="w", pady=14)

    def save(self):
        if self.form["new"] != self.form["again"]:
            raise ValidationError("The two new passwords are not the same.")
        self.bank.auth.change_password(self.user, self.form["current"], self.form["new"])
        self.form.clear()
        messagebox.showinfo("Done", "Your password was changed.")
