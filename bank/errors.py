"""Errors that are safe to show to the person using the program."""


class BankError(Exception):
    """Base class for every expected problem."""


class ValidationError(BankError):
    """The input is missing or has the wrong format."""


class PermissionDenied(BankError):
    """The signed-in user may not do this."""


class NotFound(BankError):
    """The account, loan or user does not exist."""


class InsufficientFunds(BankError):
    """The balance is too low for this payment."""


class DatabaseUnavailable(BankError):
    """The database file cannot be opened."""
