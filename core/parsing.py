"""Shared parsers for user-supplied input.

Logic classes convert raw text from the UI into typed values at the logic
boundary (``40-code-style.md``). Keeping the parsers here means every module
shares one implementation instead of declaring a private copy of the same
branching, which is what ``10-architecture.md`` asks for when a helper is used
by more than one module.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Union

#: Date format used by every date input in the application.
DATE_FORMAT = "%Y-%m-%d"

#: Default used when a decimal field is left empty.
ZERO_DECIMAL = Decimal("0")


def parse_decimal(
    value: str,
    field_label: str,
    default: Union[Decimal, str] = ZERO_DECIMAL,
) -> Decimal:
    """Parse a user-supplied decimal string.

    Thousand separators (``","``) are stripped so both ``1,250.50`` and
    ``1250.50`` are accepted.

    Args:
        value: Raw text from the UI.
        field_label: Indonesian label used in the error message.
        default: Value returned when ``value`` is empty.

    Raises:
        ValueError: When the text is not a valid decimal number.
    """
    raw = (value or "").strip().replace(",", "")
    if raw == "":
        return default if isinstance(default, Decimal) else Decimal(default)
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_label} harus berupa angka yang valid.") from exc


def parse_int(value: str, field_label: str, default: int = 0) -> int:
    """Parse a user-supplied integer string, defaulting empty input to ``default``.

    Raises:
        ValueError: When the text is not a valid integer.
    """
    raw = (value or "").strip()
    if raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{field_label} harus berupa bilangan bulat.") from exc


def parse_date(value: str, default: date | None = None) -> date:
    """Parse a ``YYYY-MM-DD`` date string, defaulting empty input to today.

    Raises:
        ValueError: When the text is not a valid ``YYYY-MM-DD`` date.
    """
    raw = (value or "").strip()
    if not raw:
        return default if default is not None else date.today()
    try:
        return datetime.strptime(raw, DATE_FORMAT).date()
    except ValueError as exc:
        raise ValueError("Tanggal harus dalam format YYYY-MM-DD.") from exc
