"""Input checks and money conversion.

Money is stored in the database as a whole number of paisa (Rs 1 = 100 paisa),
because float values such as 0.1 + 0.2 do not add up exactly.
"""

import re
from decimal import Decimal, InvalidOperation

from .errors import ValidationError

MAX_AMOUNT = 100_000_000_00  # Rs 100 million, in paisa


def to_paisa(text) -> int:
    """Convert '1,500.50' to 150050."""
    try:
        value = Decimal(str(text).replace(",", "").strip())
    except InvalidOperation:
        raise ValidationError("Enter the amount as a number, for example 1500.") from None
    if not value.is_finite() or value <= 0:
        raise ValidationError("The amount must be more than zero.")
    if value * 100 > MAX_AMOUNT:
        raise ValidationError("The amount is above the limit of Rs 100,000,000.")
    if value * 100 != int(value * 100):
        raise ValidationError("Use at most two decimal places.")
    return int(value * 100)


def format_money(paisa: int) -> str:
    sign = "-" if paisa < 0 else ""
    return f"{sign}Rs {Decimal(abs(paisa)) / 100:,.2f}"


def clean_text(value: str, label: str, minimum: int = 2, maximum: int = 100) -> str:
    value = " ".join(value.split())
    if not minimum <= len(value) <= maximum:
        raise ValidationError(f"{label} must have {minimum} to {maximum} characters.")
    return value


def clean_username(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.]{3,30}", value):
        raise ValidationError(
            "Username must have 3 to 30 letters, numbers, dots or underscores."
        )
    return value


def clean_cnic(value: str) -> str:
    digits = re.sub(r"[\s-]", "", value)
    if not re.fullmatch(r"[0-9]{13}", digits):
        raise ValidationError("CNIC must have 13 digits, for example 35202-1234567-1.")
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def clean_phone(value: str) -> str:
    digits = re.sub(r"[\s-]", "", value)
    if not re.fullmatch(r"03[0-9]{9}", digits):
        raise ValidationError("Phone must look like 03001234567.")
    return digits


def check_password(value: str) -> str:
    if len(value) < 8:
        raise ValidationError("Password must have at least 8 characters.")
    return value
