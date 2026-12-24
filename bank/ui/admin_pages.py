"""Screens for bank staff."""

from tkinter import messagebox, ttk

from ..models import ACTIVE, CLOSED, FROZEN, PENDING, REJECTED
from ..validation import format_money, to_paisa
from .common_pages import ProfilePage, StatementPanel
from .widgets import Form, Page, Table, button, local_time


class DashboardPage(Page):
    title = "Dashboard"

    def build(self):
        s = self.bank.reports.summary(self.user)
        self.cards([
            ("Customers", s["customers"]),
            ("Open accounts", s["accounts"]),
            ("Total deposits held", format_money(s["balance"])),
        ])
        ttk.Frame(self, height=10).pack()
        self.cards([
            ("Requests waiting", s["waiting"]),
            ("Active loans", s["loans"]),
            ("Loans still owed", format_money(s["owed"])),
        ])
        self.heading("Activity in the last 30 days")
        table = Table(self, [("Type", 220, "w"), ("Transactions", 140, "e"), ("Total", 200, "e")])
        table.fill([
            (row["kind"], (row["kind"], row["count"], format_money(row["total"])))
            for row in self.bank.reports.activity(self.user)
        ])
        table.pack(fill="both", expand=True)


class RequestsPage(Page):
    title = "Requests"

    def build(self):
        self.heading("New accounts")
        self.accounts = Table(self, [
            ("Account number", 140, "w"), ("Customer", 220, "w"), ("Type", 100, "w"),
            ("Requested", 180, "w"),
        ], height=4)
        self.accounts.pack(fill="both", expand=True)
        self.decision_buttons(self.decide_account)
        self.heading("Loan applications")
        self.loans = Table(self, [
            ("Loan", 90, "w"), ("Customer", 170, "w"), ("Account", 120, "w"),
            ("Purpose", 170, "w"), ("Months", 70, "e"), ("Amount", 140, "e"),
        ], height=4)
        self.loans.pack(fill="both", expand=True)
        self.decision_buttons(self.decide_loan)
        self.refresh()

    def decision_buttons(self, action):
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=(8, 0))
        button(row, "Approve selected", lambda: action(True), "Primary.TButton").pack(side="left")
        button(row, "Reject selected", lambda: action(False)).pack(side="left", padx=8)

    def refresh(self):
        self.accounts.fill([
            (a.number, (a.number, a.owner_name, a.kind, local_time(a.opened_at)))
            for a in self.bank.accounts.all_accounts(self.user, status=PENDING)
        ])
        self.loans.fill([
            (l["id"], (l["id"], l["owner_name"], l["account"], l["purpose"], l["months"],
                        format_money(l["principal"])))
            for l in self.bank.loans.all_loans(self.user, PENDING)
        ])

    def decide_account(self, approve):
        self.bank.accounts.decide_request(self.user, self.accounts.selected(), approve)
        self.refresh()

    def decide_loan(self, approve):
        loan = self.loans.selected()
        if approve:
            self.bank.loans.approve(self.user, loan)
        else:
            self.bank.loans.reject(self.user, loan)
        self.refresh()


class CashPage(Page):
    title = "Cash counter"

    def build(self):
        self.form = Form(self)
        self.form.entry("number", "Account number")
        self.form.entry("amount", "Amount (Rs)")
        self.form.entry("note", "Note (optional)")
        self.form.pack(anchor="w")
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=16)
        accounts = self.bank.accounts
        button(row, "Deposit", lambda: self.move("Deposit", accounts.deposit),
               "Primary.TButton").pack(side="left")
        button(row, "Withdraw", lambda: self.move("Withdraw", accounts.withdraw)).pack(
            side="left", padx=8
        )

    def move(self, word, action):
        amount = to_paisa(self.form["amount"])
        account = self.bank.accounts.get(self.user, self.form["number"])
        if not messagebox.askyesno(
            f"Confirm: {word}",
            f"{word} {format_money(amount)}\n"
            f"Account {account.number}, {account.owner_name}\n"
            f"Balance now: {format_money(account.balance)}",
        ):
            return
        ref = action(self.user, account.number, amount, self.form["note"])
        after = self.bank.accounts.get(self.user, account.number)
        self.form.clear()
        messagebox.showinfo(
            "Done", f"New balance: {format_money(after.balance)}\nReference: {ref}"
        )


class AccountsPage(Page):
    title = "Accounts"

    def build(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        self.search = ttk.Entry(bar, width=28)
        self.search.pack(side="left")
        self.status = ttk.Combobox(
            bar, state="readonly", width=12,
            values=["All", *(s.title() for s in (ACTIVE, FROZEN, PENDING, CLOSED, REJECTED))],
        )
        self.status.current(0)
        self.status.pack(side="left", padx=8)
        find = button(bar, "Search", self.refresh)
        find.pack(side="left")
        self.search.bind("<Return>", lambda _: find.invoke())
        button(bar, "Pay monthly profit", self.pay_profit).pack(side="right")

        self.table = Table(self, [
            ("Account number", 130, "w"), ("Customer", 200, "w"), ("Type", 90, "w"),
            ("Status", 90, "w"), ("Balance", 150, "e"),
        ], height=5)
        self.table.pack(fill="both", expand=True)
        row = ttk.Frame(self)
        row.pack(anchor="w", pady=8)
        accounts = self.bank.accounts
        button(row, "Show statement", lambda: self.panel.show(self.table.selected()),
               "Primary.TButton").pack(side="left")
        button(row, "Freeze", lambda: self.change(accounts.freeze)).pack(side="left", padx=8)
        button(row, "Unfreeze", lambda: self.change(accounts.unfreeze)).pack(side="left")
        button(row, "Close account", self.close).pack(side="left", padx=8)
        self.panel = StatementPanel(self, self)
        self.panel.pack(fill="both", expand=True)
        self.refresh()

    def refresh(self):
        status = self.status.get().lower()
        self.table.fill([
            (a.number, (a.number, a.owner_name, a.kind, a.status.title(),
                        format_money(a.balance)))
            for a in self.bank.accounts.all_accounts(
                self.user, self.search.get(), "" if status == "all" else status
            )
        ])

    def change(self, action):
        action(self.user, self.table.selected())
        self.refresh()

    def close(self):
        number = self.table.selected()
        account = self.bank.accounts.get(self.user, number)
        if messagebox.askyesno(
            "Close account",
            f"Close account {number} of {account.owner_name}? This cannot be undone.\n"
            f"The balance of {format_money(account.balance)} is paid out in cash.",
        ):
            paid = self.bank.accounts.close_account(self.user, number)
            self.refresh()
            messagebox.showinfo("Closed", f"Cash to hand over: {format_money(paid)}")

    def pay_profit(self):
        if messagebox.askyesno(
            "Monthly profit",
            "Pay this month's profit to all active Savings accounts?\n"
            "An account that already received it is skipped.",
        ):
            count, total = self.bank.accounts.pay_monthly_profit(self.user)
            self.refresh()
            messagebox.showinfo("Done", f"{count} accounts received {format_money(total)}.")


class CustomersPage(Page):
    title = "Customers"

    def build(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 8))
        self.search = ttk.Entry(bar, width=34)
        self.search.pack(side="left", padx=(0, 8))
        find = button(bar, "Search", self.refresh)
        find.pack(side="left")
        self.search.bind("<Return>", lambda _: find.invoke())
        self.table = Table(self, [
            ("Name", 180, "w"), ("Username", 120, "w"), ("CNIC", 150, "w"),
            ("Phone", 120, "w"), ("Address", 240, "w"),
        ])
        self.table.pack(fill="both", expand=True)
        self.refresh()

    def refresh(self):
        self.table.fill([
            (c.username, (c.full_name, c.username, c.cnic, c.phone, c.address))
            for c in self.bank.auth.customers(self.user, self.search.get())
        ])


class AllLoansPage(Page):
    title = "Loans"

    def build(self):
        table = Table(self, [
            ("Loan", 80, "w"), ("Customer", 160, "w"), ("Account", 110, "w"),
            ("Status", 90, "w"), ("Borrowed", 130, "e"), ("Total to repay", 130, "e"),
            ("Still owed", 130, "e"),
        ])
        table.fill([
            (l["id"], (l["id"], l["owner_name"], l["account"], l["status"].title(),
                        format_money(l["principal"]), format_money(l["total"]),
                        format_money(l["outstanding"])))
            for l in self.bank.loans.all_loans(self.user)
        ])
        table.pack(fill="both", expand=True)


class TransactionsPage(Page):
    title = "Latest transactions"

    def build(self):
        table = Table(self, [
            ("Date", 175, "w"), ("Reference", 100, "w"), ("Account", 110, "w"),
            ("Type", 120, "w"), ("Note", 130, "w"), ("Done by", 90, "w"), ("Amount", 130, "e"),
        ])
        table.fill([
            (e["id"], (local_time(e["at"]), e["ref"], e["account"], e["kind"], e["note"],
                        e["done_by"], format_money(e["amount"])))
            for e in self.bank.reports.recent(self.user)
        ])
        table.pack(fill="both", expand=True)


class StaffPage(Page):
    title = "Add administrator"

    def build(self):
        self.form = Form(self)
        self.form.entry("name", "Full name")
        self.form.entry("username", "Username")
        self.form.entry("password", "Password (at least 8 characters)", secret=True)
        self.form.pack(anchor="w")
        button(self, "Add administrator", self.save, "Primary.TButton").pack(anchor="w", pady=16)

    def save(self):
        user = self.bank.auth.create_admin(
            self.user, self.form["username"], self.form["name"], self.form["password"]
        )
        self.form.clear()
        messagebox.showinfo("Added", f"{user.full_name} can now sign in as {user.username}.")


ADMIN_PAGES = [
    DashboardPage, RequestsPage, CashPage, AccountsPage, CustomersPage,
    AllLoansPage, TransactionsPage, StaffPage, ProfilePage,
]
