"""Domain classes: users and the types of bank account."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from .errors import ValidationError

ADMIN = "admin"
CUSTOMER = "customer"

PENDING, ACTIVE, FROZEN = "pending", "active", "frozen"
CLOSED, REJECTED, PAID = "closed", "rejected", "paid"


@dataclass(frozen=True)
class User:
    username: str
    full_name: str
    role: str
    cnic: str = ""
    phone: str = ""
    address: str = ""

    @classmethod
    def from_row(cls, row: dict) -> "User":
        return cls(
            username=row["username"],
            full_name=row["full_name"],
            role=row["role"],
            cnic=row["cnic"] or "",
            phone=row["phone"] or "",
            address=row["address"] or "",
        )


@dataclass
class Account(ABC):
    """Rules shared by every account. Subclasses set what differs."""

    number: str
    owner: str
    owner_name: str
    balance: int
    status: str
    opened_at: datetime

    kind = ""
    minimum_balance = 0  # paisa that must stay in the account

    @property
    def available(self) -> int:
        return max(0, self.balance - self.minimum_balance)

    @abstractmethod
    def monthly_profit(self) -> int:
        """Profit in paisa for one month on the current balance."""

    @staticmethod
    def from_row(row: dict) -> "Account":
        return account_class(row["kind"])(
            number=str(row["number"]),
            owner=row["owner"],
            owner_name=row["owner_name"],
            balance=row["balance"],
            status=row["status"],
            opened_at=datetime.fromisoformat(row["opened_at"]),
        )


class SavingsAccount(Account):
    """Earns monthly profit, but Rs 1,000 must stay in it."""

    kind = "Savings"
    minimum_balance = 1_000_00
    yearly_rate_percent = 9

    def monthly_profit(self) -> int:
        return self.balance * self.yearly_rate_percent // (100 * 12)


class CurrentAccount(Account):
    """For daily use: no minimum balance and no profit."""

    kind = "Current"

    def monthly_profit(self) -> int:
        return 0


ACCOUNT_TYPES = {cls.kind: cls for cls in (SavingsAccount, CurrentAccount)}


def account_class(kind: str) -> type[Account]:
    try:
        return ACCOUNT_TYPES[kind]
    except KeyError:
        raise ValidationError("Choose Savings or Current.") from None
