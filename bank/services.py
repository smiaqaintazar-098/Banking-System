"""Business rules. Every screen goes through these classes.

Each method that needs a signed-in person takes that User as `actor`, and the
@allow decorator checks the role before the method runs.
"""

import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from functools import wraps

from . import validation as v
from .database import Database
from .errors import InsufficientFunds, NotFound, PermissionDenied, ValidationError
from .models import (
    ACTIVE, ADMIN, CLOSED, CUSTOMER, FROZEN, PAID, PENDING, REJECTED,
    Account, User, account_class,
)
from .security import hash_password, verify_password

LOAN_YEARLY_RATE_PERCENT = 12
LOAN_MONTHS = (6, 12, 24, 36)
FIRST_ACCOUNT_NUMBER = 1000000001

# Queries that several methods share.
ACCOUNTS = """SELECT accounts.*, users.full_name AS owner_name
              FROM accounts JOIN users ON users.username = accounts.owner"""
LOANS = """SELECT loans.*, accounts.owner, users.full_name AS owner_name
           FROM loans
           JOIN accounts ON accounts.number = loans.account
           JOIN users ON users.username = accounts.owner"""


def utc_text(moment: datetime | None = None) -> str:
    """A time as UTC text. The fixed width makes text order equal time order."""
    moment = moment or datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def allow(*roles):
    """Decorator: refuse the call unless the actor has one of these roles."""

    def decorate(method):
        @wraps(method)
        def wrapper(self, actor: User, *args, **kwargs):
            if actor.role not in roles:
                raise PermissionDenied("You do not have permission to do this.")
            return method(self, actor, *args, **kwargs)

        return wrapper

    return decorate


class Service:
    def __init__(self, database: Database):
        self.db = database


class AuthService(Service):
    """Registration, sign-in and passwords."""

    def needs_first_admin(self) -> bool:
        return self.db.one("SELECT 1 FROM users WHERE role = ?", (ADMIN,)) is None

    def create_first_admin(self, username: str, full_name: str, password: str) -> User:
        if not self.needs_first_admin():
            raise PermissionDenied("An administrator already exists.")
        return self._insert(username, full_name, password, ADMIN)

    @allow(ADMIN)
    def create_admin(self, actor, username: str, full_name: str, password: str) -> User:
        return self._insert(username, full_name, password, ADMIN)

    def register_customer(
        self, username, full_name, password, cnic, phone, address
    ) -> User:
        return self._insert(
            username, full_name, password, CUSTOMER,
            cnic=v.clean_cnic(cnic),
            phone=v.clean_phone(phone),
            address=v.clean_text(address, "Address", 5, 200),
        )

    def _insert(
        self, username, full_name, password, role, cnic=None, phone=None, address=None
    ) -> User:
        username = v.clean_username(username)
        full_name = v.clean_text(full_name, "Full name")
        hashed = hash_password(v.check_password(password))
        try:
            self.db.execute(
                """INSERT INTO users
                   (username, full_name, password, role, cnic, phone, address, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (username, full_name, hashed, role, cnic, phone, address, utc_text()),
            )
        except sqlite3.IntegrityError as error:
            if "users.cnic" in str(error):
                raise ValidationError("This CNIC is already registered.") from None
            raise ValidationError("This username is already taken.") from None
        return User(username, full_name, role, cnic or "", phone or "", address or "")

    def login(self, username: str, password: str) -> User:
        row = self.db.one(
            "SELECT * FROM users WHERE username = ?", (username.strip().lower(),)
        )
        if row is None or not verify_password(password, row["password"]):
            raise ValidationError("Wrong username or password.")
        return User.from_row(row)

    @allow(ADMIN, CUSTOMER)
    def change_password(self, actor, current: str, new: str) -> None:
        self.login(actor.username, current)
        self.db.execute(
            "UPDATE users SET password = ? WHERE username = ?",
            (hash_password(v.check_password(new)), actor.username),
        )

    @allow(ADMIN)
    def customers(self, actor, search: str = "") -> list[User]:
        condition, values = _search(search, "username", "full_name", "cnic", "phone")
        rows = self.db.all(
            f"SELECT * FROM users WHERE role = ? AND {condition} ORDER BY full_name",
            (CUSTOMER, *values),
        )
        return [User.from_row(row) for row in rows]


class AccountService(Service):
    """Accounts, cash, transfers and the record of transactions."""

    # ----- opening and looking up accounts -----

    @allow(CUSTOMER)
    def request_account(self, actor, kind: str) -> Account:
        account_class(kind)  # validates the type
        with self.db.transaction():
            if self.db.one(
                "SELECT 1 FROM accounts WHERE owner = ? AND kind = ? AND status = ?",
                (actor.username, kind, PENDING),
            ):
                raise ValidationError(
                    f"Your last {kind} request is still waiting for approval."
                )
            number = self.db.one(
                "SELECT COALESCE(MAX(number) + 1, ?) AS next FROM accounts",
                (FIRST_ACCOUNT_NUMBER,),
            )["next"]
            self.db.execute(
                """INSERT INTO accounts (number, owner, kind, status, opened_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (number, actor.username, kind, PENDING, utc_text()),
            )
        return self._load(number)

    @allow(ADMIN)
    def decide_request(self, actor, number: str, approve: bool) -> None:
        self._change_status(number, PENDING, ACTIVE if approve else REJECTED)

    @allow(ADMIN)
    def freeze(self, actor, number: str) -> None:
        self._change_status(number, ACTIVE, FROZEN)

    @allow(ADMIN)
    def unfreeze(self, actor, number: str) -> None:
        self._change_status(number, FROZEN, ACTIVE)

    def _change_status(self, number: str, old: str, new: str) -> None:
        changed = self.db.execute(
            "UPDATE accounts SET status = ? WHERE number = ? AND status = ?",
            (new, number, old),
        ).rowcount
        if not changed:
            raise ValidationError(f"Only an account that is {old} can be changed to {new}.")

    @allow(ADMIN, CUSTOMER)
    def my_accounts(self, actor) -> list[Account]:
        rows = self.db.all(f"{ACCOUNTS} WHERE owner = ? ORDER BY number", (actor.username,))
        return [Account.from_row(row) for row in rows]

    @allow(ADMIN)
    def all_accounts(self, actor, search: str = "", status: str = "") -> list[Account]:
        condition, values = _search(search, "number", "owner", "full_name")
        if status:
            condition += " AND status = ?"
            values.append(status)
        rows = self.db.all(f"{ACCOUNTS} WHERE {condition} ORDER BY number", values)
        return [Account.from_row(row) for row in rows]

    @allow(ADMIN, CUSTOMER)
    def get(self, actor, number: str) -> Account:
        """One account. Customers can open only their own."""
        account = self._load(number)
        if actor.role == CUSTOMER and account.owner != actor.username:
            raise NotFound("No account has this number.")
        return account

    @allow(ADMIN, CUSTOMER)
    def recipient_name(self, actor, number: str) -> str:
        """Shows who will receive a transfer, and nothing else about them."""
        account = self._load(number)
        if account.status != ACTIVE:
            raise ValidationError("This account cannot receive money right now.")
        return account.owner_name

    def _load(self, number) -> Account:
        row = self.db.one(f"{ACCOUNTS} WHERE number = ?", (str(number).strip(),))
        if row is None:
            raise NotFound("No account has this number.")
        return Account.from_row(row)

    # ----- moving money -----

    @allow(ADMIN)
    def deposit(self, actor, number: str, amount: int, note: str = "") -> str:
        with self.db.transaction():
            ref = self.new_ref()
            self.credit(number, amount, "Deposit", ref, actor, note=note)
        return ref

    @allow(ADMIN)
    def withdraw(self, actor, number: str, amount: int, note: str = "") -> str:
        with self.db.transaction():
            ref = self.new_ref()
            self.debit(number, amount, "Withdrawal", ref, actor, note=note)
        return ref

    @allow(CUSTOMER)
    def transfer(self, actor, source: str, target: str, amount: int, note: str = "") -> str:
        source, target = source.strip(), target.strip()
        if source == target:
            raise ValidationError("Choose two different accounts.")
        self.get(actor, source)  # the source must belong to the customer
        self._load(target)
        # If the second step fails, the first one is rolled back.
        with self.db.transaction():
            ref = self.new_ref()
            self.debit(source, amount, "Transfer out", ref, actor, target, note)
            self.credit(target, amount, "Transfer in", ref, actor, source, note)
        return ref

    def credit(self, number, amount, kind, ref, actor, other=None, note="") -> None:
        """Put money in. Call it inside a database transaction."""
        _check_amount(amount)
        account = self._active(number)
        self._move(account, amount, kind, ref, actor, other, note)

    def debit(self, number, amount, kind, ref, actor, other=None, note="") -> None:
        """Take money out. Call it inside a database transaction."""
        _check_amount(amount)
        account = self._active(number)
        if amount > account.available:
            message = f"Not enough money. Available: {v.format_money(account.available)}."
            if account.minimum_balance:
                minimum = v.format_money(account.minimum_balance)
                message += f" A {account.kind} account must keep {minimum}."
            raise InsufficientFunds(message)
        self._move(account, -amount, kind, ref, actor, other, note)

    def _active(self, number) -> Account:
        account = self._load(number)
        if account.status != ACTIVE:
            raise ValidationError(f"Account {account.number} is {account.status}, not active.")
        return account

    def _move(self, account, change, kind, ref, actor, other=None, note="") -> None:
        """Change the balance and write the matching transaction."""
        balance = account.balance + change
        self.db.execute(
            "UPDATE accounts SET balance = ? WHERE number = ?", (balance, account.number)
        )
        self.db.execute(
            """INSERT INTO transactions
               (ref, account, kind, amount, balance_after, other_account, note, done_by, at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ref, account.number, kind, change, balance, other, note.strip()[:100],
             actor.username, utc_text()),
        )

    def new_ref(self) -> str:
        last = self.db.one("SELECT COALESCE(MAX(id), 0) AS id FROM transactions")["id"]
        return f"TXN{last + 1:07d}"

    # ----- closing and profit -----

    @allow(ADMIN)
    def close_account(self, actor, number: str) -> int:
        """Close an account and return the cash to hand over, in paisa."""
        with self.db.transaction():
            account = self._active(number)
            if self.db.one(
                "SELECT 1 FROM loans WHERE account = ? AND status IN (?, ?)",
                (number, PENDING, ACTIVE),
            ):
                raise ValidationError(
                    "This account has an open loan. Settle the loan first."
                )
            if account.balance:
                self._move(account, -account.balance, "Closing payout", self.new_ref(), actor)
            self._change_status(number, ACTIVE, CLOSED)
        return account.balance

    @allow(ADMIN)
    def pay_monthly_profit(self, actor) -> tuple[int, int]:
        """Pay this month's profit once per account: (accounts paid, total)."""
        month = datetime.now().strftime("%Y-%m")
        count = total = 0
        with self.db.transaction():
            rows = self.db.all(
                f"{ACCOUNTS} WHERE status = ? AND profit_month <> ?", (ACTIVE, month)
            )
            for account in map(Account.from_row, rows):
                profit = account.monthly_profit()
                if profit <= 0:
                    continue
                self._move(account, profit, "Profit", self.new_ref(), actor, note=month)
                self.db.execute(
                    "UPDATE accounts SET profit_month = ? WHERE number = ?",
                    (month, account.number),
                )
                count += 1
                total += profit
        return count, total

    # ----- statement -----

    @allow(ADMIN, CUSTOMER)
    def statement(
        self, actor, number: str, start: date | None = None, end: date | None = None
    ) -> list[dict]:
        self.get(actor, number)
        if start and end and start > end:
            raise ValidationError("The From date must be before the To date.")
        sql, values = "SELECT * FROM transactions WHERE account = ?", [number]
        if start:
            sql += " AND at >= ?"
            values.append(utc_text(datetime.combine(start, time.min)))
        if end:
            sql += " AND at < ?"
            values.append(utc_text(datetime.combine(end + timedelta(days=1), time.min)))
        return _with_times(self.db.all(f"{sql} ORDER BY id DESC", values))


class LoanService(Service):
    """Loan requests, approval and repayment."""

    def __init__(self, database: Database, accounts: AccountService):
        super().__init__(database)
        self.accounts = accounts

    @staticmethod
    def quote(principal: int, months: int) -> tuple[int, int]:
        """(total to repay, monthly instalment), with flat yearly interest."""
        if months not in LOAN_MONTHS:
            raise ValidationError("Choose one of the listed loan periods.")
        total = principal + principal * LOAN_YEARLY_RATE_PERCENT * months // (100 * 12)
        return total, -(-total // months)  # the instalment is rounded up

    @allow(CUSTOMER)
    def apply(self, actor, number: str, principal: int, months: int, purpose: str) -> int:
        _check_amount(principal)
        purpose = v.clean_text(purpose, "Purpose", 3, 100)
        total, instalment = self.quote(principal, months)
        with self.db.transaction():
            if self.accounts.get(actor, number).status != ACTIVE:
                raise ValidationError("Choose an active account for the loan.")
            if self.db.one(
                f"{LOANS} WHERE owner = ? AND loans.status IN (?, ?)",
                (actor.username, PENDING, ACTIVE),
            ):
                raise ValidationError("You already have an open loan.")
            return self.db.execute(
                """INSERT INTO loans (account, principal, months, total, instalment,
                                      outstanding, purpose, status, at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (number, principal, months, total, instalment, total, purpose, PENDING,
                 utc_text()),
            ).lastrowid

    @allow(CUSTOMER)
    def my_loans(self, actor) -> list[dict]:
        return self.db.all(f"{LOANS} WHERE owner = ? ORDER BY id DESC", (actor.username,))

    @allow(ADMIN)
    def all_loans(self, actor, status: str = "") -> list[dict]:
        return self.db.all(
            f"{LOANS} WHERE ? IN ('', loans.status) ORDER BY id DESC", (status,)
        )

    @allow(ADMIN)
    def reject(self, actor, loan_id: int) -> None:
        with self.db.transaction():
            self._decide(loan_id, REJECTED)

    @allow(ADMIN)
    def approve(self, actor, loan_id: int) -> None:
        """Mark the loan active and pay it into the customer's account."""
        with self.db.transaction():
            loan = self._decide(loan_id, ACTIVE)
            self.accounts.credit(
                loan["account"], loan["principal"], "Loan received",
                self.accounts.new_ref(), actor, note=f"Loan {loan_id}",
            )

    def _decide(self, loan_id: int, status: str) -> dict:
        loan = self.db.one("SELECT * FROM loans WHERE id = ?", (loan_id,))
        if loan is None or loan["status"] != PENDING:
            raise ValidationError("This loan is not waiting for a decision.")
        self.db.execute("UPDATE loans SET status = ? WHERE id = ?", (status, loan_id))
        return loan

    @allow(CUSTOMER)
    def repay(self, actor, loan_id: int, amount: int) -> int:
        """Pay part or all of a loan. Returns what is still owed."""
        with self.db.transaction():
            loan = self.db.one(
                f"{LOANS} WHERE id = ? AND owner = ?", (loan_id, actor.username)
            )
            if loan is None or loan["status"] != ACTIVE:
                raise ValidationError("Choose an active loan.")
            if amount > loan["outstanding"]:
                raise ValidationError("The payment is more than the amount still owed.")
            self.accounts.debit(
                loan["account"], amount, "Loan repayment",
                self.accounts.new_ref(), actor, note=f"Loan {loan_id}",
            )
            left = loan["outstanding"] - amount
            self.db.execute(
                "UPDATE loans SET outstanding = ?, status = ? WHERE id = ?",
                (left, ACTIVE if left else PAID, loan_id),
            )
        return left


class ReportService(Service):
    """Figures for the dashboard, made with SQL COUNT, SUM and GROUP BY."""

    @allow(ADMIN)
    def summary(self, actor) -> dict:
        return self.db.one(
            """SELECT
                 (SELECT COUNT(*) FROM users WHERE role = 'customer') AS customers,
                 (SELECT COUNT(*) FROM accounts WHERE status IN ('active', 'frozen'))
                   AS accounts,
                 (SELECT COALESCE(SUM(balance), 0) FROM accounts) AS balance,
                 (SELECT COUNT(*) FROM loans WHERE status = 'active') AS loans,
                 (SELECT COALESCE(SUM(outstanding), 0) FROM loans WHERE status = 'active')
                   AS owed,
                 (SELECT COUNT(*) FROM accounts WHERE status = 'pending')
                   + (SELECT COUNT(*) FROM loans WHERE status = 'pending') AS waiting"""
        )

    @allow(ADMIN)
    def activity(self, actor, days: int = 30) -> list[dict]:
        """Number and total of transactions of each kind in the last days."""
        start = datetime.now(timezone.utc) - timedelta(days=days)
        return self.db.all(
            """SELECT kind, COUNT(*) AS count, SUM(ABS(amount)) AS total
               FROM transactions WHERE at >= ? GROUP BY kind ORDER BY total DESC""",
            (utc_text(start),),
        )

    @allow(ADMIN)
    def recent(self, actor, limit: int = 200) -> list[dict]:
        return _with_times(
            self.db.all("SELECT * FROM transactions ORDER BY id DESC LIMIT ?", (limit,))
        )


class Bank:
    """One object that gives the screens every service."""

    def __init__(self, database: Database):
        self.database = database
        self.auth = AuthService(database)
        self.accounts = AccountService(database)
        self.loans = LoanService(database, self.accounts)
        self.reports = ReportService(database)


def _check_amount(amount: int) -> None:
    if not isinstance(amount, int) or not 0 < amount <= v.MAX_AMOUNT:
        raise ValidationError("The amount is not valid.")


def _search(text: str, *columns: str) -> tuple[str, list]:
    """An SQL condition that finds the text in any column, and its values."""
    text = text.strip()
    if not text:
        return "1 = 1", []
    for special in ("\\", "%", "_"):  # these have a special meaning in LIKE
        text = text.replace(special, "\\" + special)
    condition = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in columns)
    return f"({condition})", [f"%{text}%"] * len(columns)


def _with_times(rows: list[dict]) -> list[dict]:
    """Turn the stored time text back into datetime objects."""
    return [{**row, "at": datetime.fromisoformat(row["at"])} for row in rows]
