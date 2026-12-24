"""Screens for customers."""

from tkinter import messagebox, ttk

from ..errors import BankError
from ..models import ACCOUNT_TYPES, ACTIVE, PENDING, REJECTED
from ..services import LOAN_MONTHS, LOAN_YEARLY_RATE_PERCENT
from ..validation import format_money, to_paisa
from .common_pages import ProfilePage, StatementPanel
from .widgets import Form, Page, Table, button, local_time


class OverviewPage(Page):
    title = "My accounts"

    def build(self):
        accounts = self.bank.accounts.my_accounts(self.user)
        owed = sum(
            loan["outstanding"] for loan in self.bank.loans.my_loans(self.user)
            if loan["status"] == ACTIVE
        )
        self.cards([
            ("Total balance", format_money(sum(a.balance for a in accounts))),
            ("Active accounts", sum(a.status == ACTIVE for a in accounts)),
            ("Loan still owed", format_money(owed)),
        ])
        self.heading("Accounts")
        table = Table(self, [
            ("Account number", 140, "w"), ("Type", 100, "w"), ("Status", 100, "w"),
            ("Opened", 170, "w"), ("Balance", 140, "e"), ("Can be spent", 140, "e"),
        ], height=5)
        table.fill([
            (a.number, (a.number, a.kind, a.status.title(), local_time(a.opened_at),
                        format_money(a.balance), format_money(a.available)))
            for a in accounts
        ])
        table.pack(fill="both", expand=True)

        self.heading("Open a new account")
        row = ttk.Frame(self)
        row.pack(anchor="w")
        self.kind = ttk.Combobox(row, values=list(ACCOUNT_TYPES), state="readonly", width=16)
        self.kind.current(0)
        self.kind.pack(side="left", padx=(0, 10))
        button(row, "Send request", self.request, "Primary.TButton").pack(side="left")
        ttk.Label(
            self, style="Muted.TLabel",
            text="Savings earns 9% yearly profit and must keep Rs 1,000. "
                 "Current has no minimum and no profit.",
        ).pack(anchor="w", pady=(8, 0))

    def request(self):
        account = self.bank.accounts.request_account(self.user, self.kind.get())
        messagebox.showinfo(
            "Request sent", f"Account {account.number} will open when the bank approves it."
        )
        self.app.show(OverviewPage)


def active_numbers(page) -> list[str]:
    return [a.number for a in page.bank.accounts.my_accounts(page.user) if a.status == ACTIVE]


class TransferPage(Page):
    title = "Transfer money"

    def build(self):
        numbers = active_numbers(self)
        if not numbers:
            ttk.Label(self, text="You need an active account first.").pack(anchor="w")
            return
        self.form = Form(self)
        self.form.choice("source", "From account", numbers)
        self.form.inputs["source"].bind("<<ComboboxSelected>>", self.show_balance)
        self.balance = ttk.Label(self.form, style="Muted.TLabel")
        self.balance.pack(anchor="w", pady=(4, 0))
        self.form.entry("target", "To account number")
        self.form.entry("amount", "Amount (Rs)")
        self.form.entry("note", "Note (optional)")
        self.form.pack(anchor="w")
        button(self, "Transfer", self.send, "Primary.TButton").pack(anchor="w", pady=16)
        self.show_balance()

    def show_balance(self, *_):
        account = self.bank.accounts.get(self.user, self.form["source"])
        self.balance.config(text=f"Can be spent: {format_money(account.available)}")

    def send(self):
        amount = to_paisa(self.form["amount"])
        target = self.form["target"].strip()
        name = self.bank.accounts.recipient_name(self.user, target)
        if not messagebox.askyesno(
            "Confirm transfer", f"Send {format_money(amount)} to {name} ({target})?"
        ):
            return
        ref = self.bank.accounts.transfer(
            self.user, self.form["source"], target, amount, self.form["note"]
        )
        self.form.clear()
        self.show_balance()
        messagebox.showinfo("Transfer done", f"{format_money(amount)} sent.\nReference: {ref}")


class StatementPage(Page):
    title = "Statement"

    def build(self):
        numbers = [
            a.number for a in self.bank.accounts.my_accounts(self.user)
            if a.status not in (PENDING, REJECTED)
        ]
        if not numbers:
            ttk.Label(self, text="You have no open account yet.").pack(anchor="w")
            return
        row = ttk.Frame(self)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text="Account").pack(side="left", padx=(0, 8))
        self.number = ttk.Combobox(row, values=numbers, state="readonly", width=18)
        self.number.current(0)
        self.number.pack(side="left")
        self.panel = StatementPanel(self, self)
        self.panel.pack(fill="both", expand=True)
        self.number.bind(
            "<<ComboboxSelected>>", lambda _: self.panel.show(self.number.get())
        )
        self.panel.show(numbers[0])


class LoansPage(Page):
    title = "Loans"

    def build(self):
        self.table = Table(self, [
            ("Loan", 80, "w"), ("Purpose", 140, "w"), ("Status", 80, "w"),
            ("Borrowed", 125, "e"), ("Total to repay", 125, "e"),
            ("Monthly", 115, "e"), ("Still owed", 125, "e"),
        ], height=4)
        self.table.pack(fill="both", expand=True)
        columns = ttk.Frame(self)
        columns.pack(fill="x", pady=(12, 0))

        repay = ttk.Frame(columns)
        repay.pack(side="left", anchor="n", padx=(0, 60))
        ttk.Label(repay, text="Repay the selected loan", style="Heading.TLabel").pack(anchor="w")
        self.repay_form = Form(repay)
        self.repay_form.entry("amount", "Amount (Rs)", width=26)
        self.repay_form.pack(anchor="w")
        button(repay, "Pay", self.repay, "Primary.TButton").pack(anchor="w", pady=12)

        apply = ttk.Frame(columns)
        apply.pack(side="left", anchor="n")
        ttk.Label(apply, text="Apply for a loan", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(apply, text=f"Flat interest: {LOAN_YEARLY_RATE_PERCENT}% a year",
                  style="Muted.TLabel").pack(anchor="w")
        self.form = Form(apply)
        self.form.choice("account", "Pay into account", active_numbers(self))
        self.form.entry("amount", "Amount (Rs)")
        self.form.choice("months", "Months", [str(m) for m in LOAN_MONTHS])
        self.form.entry("purpose", "Purpose")
        self.form.pack(anchor="w")
        button(apply, "Send application", self.apply, "Primary.TButton").pack(
            anchor="w", pady=12
        )
        self.refresh()

    def refresh(self):
        loans = self.bank.loans.my_loans(self.user)
        self.table.fill([
            (l["id"], (l["id"], l["purpose"], l["status"].title(),
                        format_money(l["principal"]), format_money(l["total"]),
                        format_money(l["instalment"]), format_money(l["outstanding"])))
            for l in loans
        ])
        for loan in loans:
            if loan["status"] == ACTIVE:
                self.table.tree.selection_set(loan["id"])

    def apply(self):
        if not self.form["account"]:
            raise BankError("You need an active account first.")
        amount, months = to_paisa(self.form["amount"]), int(self.form["months"])
        total, monthly = self.bank.loans.quote(amount, months)
        if not messagebox.askyesno(
            "Confirm application",
            f"Borrow {format_money(amount)} for {months} months?\n\n"
            f"Total to repay: {format_money(total)}\nMonthly: {format_money(monthly)}",
        ):
            return
        self.bank.loans.apply(
            self.user, self.form["account"], amount, months, self.form["purpose"]
        )
        self.form.clear()
        self.refresh()
        messagebox.showinfo("Sent", "The bank will decide on your application.")

    def repay(self):
        left = self.bank.loans.repay(
            self.user, self.table.selected(), to_paisa(self.repay_form["amount"])
        )
        self.repay_form.clear()
        self.refresh()
        messagebox.showinfo("Payment done", f"Still owed: {format_money(left)}")


CUSTOMER_PAGES = [OverviewPage, TransferPage, StatementPage, LoansPage, ProfilePage]
