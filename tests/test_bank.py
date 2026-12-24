"""Run:  python -m unittest -v

Each test uses its own temporary database file, so your data is never touched.
"""

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from bank.database import Database
from bank.errors import (
    BankError, InsufficientFunds, NotFound, PermissionDenied, ValidationError,
)
from bank.services import Bank
from bank.validation import clean_cnic, clean_phone, format_money, to_paisa

RS = 100  # paisa in one rupee


class ValidationTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(to_paisa("1,500.50"), 150050)
        self.assertEqual(to_paisa("0.29"), 29)
        self.assertEqual(format_money(150050), "Rs 1,500.50")
        self.assertEqual(format_money(-5), "-Rs 0.05")
        for bad in ("", "abc", "0", "-5", "1.234", "nan", "inf", "1e20"):
            with self.subTest(bad), self.assertRaises(ValidationError):
                to_paisa(bad)

    def test_cnic_and_phone(self):
        self.assertEqual(clean_cnic("3520212345671"), "35202-1234567-1")
        self.assertEqual(clean_phone("0300-1234567"), "03001234567")
        for check, bad in ((clean_cnic, "123"), (clean_phone, "12345678901")):
            with self.assertRaises(ValidationError):
                check(bad)


class BankTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.database = Database(self.path)
        self.addCleanup(self.database.close)
        self.bank = Bank(self.database)
        self.admin = self.bank.auth.create_first_admin("admin", "Bank Admin", "password1")
        self.ali = self.customer("ali", "3520211111111")
        self.sara = self.customer("sara", "3520222222222")
        self.a = self.open(self.ali, "Current", 10_000)
        self.s = self.open(self.sara, "Savings", 5_000)

    def customer(self, name, cnic):
        return self.bank.auth.register_customer(
            name, name.title(), "password1", cnic, "03001234567", "Lahore"
        )

    def open(self, user, kind, rupees):
        number = self.bank.accounts.request_account(user, kind).number
        self.bank.accounts.decide_request(self.admin, number, True)
        self.bank.accounts.deposit(self.admin, number, rupees * RS)
        return number

    def balance(self, number):
        return self.bank.accounts.get(self.admin, number).balance / RS

    def check_ledger(self):
        """Every balance must equal the sum of its transactions."""
        for account in self.bank.accounts.all_accounts(self.admin):
            entries = self.bank.accounts.statement(self.admin, account.number)
            self.assertEqual(sum(e["amount"] for e in entries), account.balance)

    def test_login_and_passwords(self):
        self.assertEqual(self.bank.auth.login("ALI", "password1").username, "ali")
        with self.assertRaises(ValidationError):
            self.bank.auth.login("ali", "wrong")
        self.bank.auth.change_password(self.ali, "password1", "new-password")
        self.bank.auth.login("ali", "new-password")
        self.assertNotIn("new-password", str(self.database.all("SELECT * FROM users")))

    def test_duplicates_are_refused(self):
        with self.assertRaisesRegex(ValidationError, "username"):
            self.customer("ali", "3520233333333")
        with self.assertRaisesRegex(ValidationError, "CNIC"):
            self.customer("other", "3520211111111")

    def test_roles_and_ownership(self):
        accounts = self.bank.accounts
        with self.assertRaises(PermissionDenied):
            accounts.deposit(self.ali, self.a, 100)
        with self.assertRaises(PermissionDenied):
            self.bank.auth.create_first_admin("x_admin", "Second", "password1")
        with self.assertRaises(NotFound):
            accounts.statement(self.ali, self.s)
        with self.assertRaises(NotFound):
            accounts.transfer(self.ali, self.s, self.a, 100)

    def test_transfer(self):
        self.bank.accounts.transfer(self.ali, self.a, self.s, 2_500 * RS, "Rent")
        self.assertEqual((self.balance(self.a), self.balance(self.s)), (7_500, 7_500))
        self.check_ledger()

    def test_minimum_balance(self):
        with self.assertRaises(InsufficientFunds):
            self.bank.accounts.withdraw(self.admin, self.s, 4_001 * RS)
        self.bank.accounts.withdraw(self.admin, self.s, 4_000 * RS)
        self.assertEqual(self.balance(self.s), 1_000)

    def test_failed_transfer_returns_the_money(self):
        self.bank.accounts.freeze(self.admin, self.s)
        with self.assertRaises(ValidationError):
            self.bank.accounts.transfer(self.ali, self.a, self.s, 100 * RS)
        with self.assertRaises(NotFound):
            self.bank.accounts.transfer(self.ali, self.a, "999", 100 * RS)
        self.assertEqual(self.balance(self.a), 10_000)
        self.check_ledger()

    def test_crash_in_the_middle_of_a_transfer(self):
        def crash(*args, **kwargs):
            raise RuntimeError("power cut")

        self.bank.accounts.credit = crash  # fails after the money was taken
        with self.assertRaises(RuntimeError):
            self.bank.accounts.transfer(self.ali, self.a, self.s, 100 * RS)
        self.assertEqual(self.balance(self.a), 10_000)
        self.check_ledger()

    def test_database_rules(self):
        for sql in (
            "UPDATE accounts SET balance = -1",
            "INSERT INTO accounts VALUES (5, 'nobody', 'Current', 0, 'active', '', '')",
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.database.execute(sql)

    def test_search(self):
        def found(text):
            return [c.username for c in self.bank.auth.customers(self.admin, text)]

        self.assertEqual(found("SAR"), ["sara"])
        self.assertEqual(found("%"), [])
        self.assertEqual(found("' OR 1=1 --"), [])
        self.assertEqual(len(self.bank.accounts.all_accounts(self.admin, self.a, "active")), 1)

    def test_simultaneous_withdrawals_cannot_overdraw(self):
        def take(_):
            database = Database(self.path)  # like a second open program
            try:
                Bank(database).accounts.withdraw(self.admin, self.a, 3_000 * RS)
                return True
            except BankError:
                return False
            finally:
                database.close()

        with ThreadPoolExecutor(8) as pool:
            done = sum(pool.map(take, range(8)))
        self.assertEqual(done, 3)
        self.assertEqual(self.balance(self.a), 1_000)
        self.check_ledger()

    def test_loan(self):
        loans = self.bank.loans
        loan = loans.apply(self.ali, self.a, 12_000 * RS, 12, "Laptop")
        with self.assertRaises(ValidationError):
            loans.apply(self.ali, self.a, 1_000 * RS, 6, "Second loan")
        loans.approve(self.admin, loan)
        with self.assertRaises(ValidationError):
            loans.approve(self.admin, loan)  # it must not pay out twice
        self.assertEqual(self.balance(self.a), 22_000)
        with self.assertRaises(ValidationError):
            self.bank.accounts.close_account(self.admin, self.a)
        with self.assertRaises(ValidationError):
            loans.repay(self.ali, loan, 13_441 * RS)  # the total is 13,440
        self.assertEqual(self.balance(self.a), 22_000)
        self.assertEqual(loans.repay(self.ali, loan, 440 * RS), 13_000 * RS)
        self.assertEqual(loans.repay(self.ali, loan, 13_000 * RS), 0)
        self.assertEqual(loans.my_loans(self.ali)[0]["status"], "paid")
        self.check_ledger()

    def test_loan_to_frozen_account_stays_pending(self):
        loan = self.bank.loans.apply(self.ali, self.a, 1_000 * RS, 6, "Books")
        self.bank.accounts.freeze(self.admin, self.a)
        with self.assertRaises(ValidationError):
            self.bank.loans.approve(self.admin, loan)
        self.assertEqual(self.bank.loans.my_loans(self.ali)[0]["status"], "pending")

    def test_profit_is_paid_once_a_month(self):
        self.assertEqual(self.bank.accounts.pay_monthly_profit(self.admin), (1, 3750))
        self.assertEqual(self.bank.accounts.pay_monthly_profit(self.admin), (0, 0))
        self.assertEqual(self.balance(self.a), 10_000)
        self.check_ledger()

    def test_close_account_pays_out(self):
        self.assertEqual(self.bank.accounts.close_account(self.admin, self.s), 5_000 * RS)
        with self.assertRaises(ValidationError):
            self.bank.accounts.deposit(self.admin, self.s, 100)
        self.check_ledger()

    def test_statement_dates(self):
        today = date.today()
        statement = self.bank.accounts.statement
        self.assertEqual(len(statement(self.ali, self.a, today, today)), 1)
        self.assertEqual(statement(self.ali, self.a, end=today - timedelta(days=1)), [])

    def test_summary(self):
        summary = self.bank.reports.summary(self.admin)
        self.assertEqual((summary["customers"], summary["accounts"]), (2, 2))
        self.assertEqual(summary["balance"], 15_000 * RS)
        self.assertEqual(self.bank.reports.activity(self.admin)[0]["kind"], "Deposit")


if __name__ == "__main__":
    unittest.main()
