"""Fill an empty database with sample data for a demonstration:

    python seed_demo.py
"""

from bank.database import Database
from bank.errors import DatabaseUnavailable
from bank.services import Bank
from bank.validation import to_paisa

PASSWORD = "demo12345"


def main() -> None:
    try:
        database = Database()
    except DatabaseUnavailable as error:
        raise SystemExit(str(error)) from None
    bank = Bank(database)
    if database.one("SELECT 1 FROM users"):
        raise SystemExit("The database already has users. Nothing was changed.")

    admin = bank.auth.create_first_admin("admin", "Bank Admin", PASSWORD)
    people = [
        ("ali", "Ali Khan", "3520211111111", "Lahore", "Current", "85000"),
        ("sara", "Sara Ahmed", "4210122222222", "Karachi", "Savings", "120000"),
        ("bilal", "Bilal Hussain", "6110133333333", "Islamabad", "Savings", "40000"),
    ]
    users, numbers = {}, {}
    for username, name, cnic, city, kind, cash in people:
        user = bank.auth.register_customer(
            username, name, PASSWORD, cnic, "03001234567", city
        )
        number = bank.accounts.request_account(user, kind).number
        bank.accounts.decide_request(admin, number, approve=True)
        bank.accounts.deposit(admin, number, to_paisa(cash), "Opening deposit")
        users[username], numbers[username] = user, number

    bank.accounts.transfer(
        users["ali"], numbers["ali"], numbers["sara"], to_paisa("12500"), "House rent"
    )
    bank.accounts.withdraw(admin, numbers["bilal"], to_paisa("5000"), "Cash")
    loan = bank.loans.apply(
        users["ali"], numbers["ali"], to_paisa("60000"), 12, "New laptop"
    )
    bank.loans.approve(admin, loan)
    bank.loans.repay(users["ali"], loan, to_paisa("5600"))

    # These two stay open, so there is something to approve in the demo.
    bank.loans.apply(users["sara"], numbers["sara"], to_paisa("200000"), 24, "Small business")
    bank.accounts.request_account(users["ali"], "Savings")

    print(f"Sample data added. The password of every user is {PASSWORD}")
    print("Administrator: admin    Customers: ali, sara, bilal")
    database.close()


if __name__ == "__main__":
    main()
