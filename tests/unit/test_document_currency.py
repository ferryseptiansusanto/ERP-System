"""Unit tests for document currency recording (``21-multi-currency.md`` rule 3).

Pure tests: no database connection. Two things are verified:

* the AR/AP documents (``customer_invoices`` / ``vendor_bills``) carry the four
  currency columns and their guards, and the guards reach PostgreSQL and the
  Alembic revision;
* :func:`~modules.consolidation.translation_service.convert_document_total`
  keeps the amount unchanged when the transaction currency is already the
  functional currency, and rejects invalid input before any query.

The rate lookup itself needs a real ``ExchangeRate`` row and is covered by
``tests/integration/test_document_currency_db.py``.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from model import Base
from modules.consolidation import translation_service as ts

DAY = date(2026, 3, 10)

#: Documents that record a transaction currency and its functional value.
DOCUMENT_TABLES = ("customer_invoices", "vendor_bills")

#: Columns this feature adds to each document.
CURRENCY_COLUMNS = (
    "currency",
    "exchange_rate",
    "total_amount",
    "amount_in_base_ccy",
)

#: ``(table, constraint prefix)`` for the generated guard names.
GUARD_PREFIXES = (
    ("customer_invoices", "ck_customer_invoice"),
    ("vendor_bills", "ck_vendor_bill"),
)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _table(name: str):
    assert name in Base.metadata.tables, f"tabel {name} tidak terdaftar"
    return Base.metadata.tables[name]


def _check(table_name: str, constraint_name: str) -> str:
    for constraint in _table(table_name).constraints:
        if (
            isinstance(constraint, CheckConstraint)
            and constraint.name == constraint_name
        ):
            return " ".join(str(constraint.sqltext).split())
    pytest.fail(f"{table_name} tidak mendeklarasikan {constraint_name}")


def _ddl(table_name: str) -> str:
    return str(
        CreateTable(_table(table_name)).compile(dialect=postgresql.dialect())
    )


VERSIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _migration_sources() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(VERSIONS_DIR.glob("*.py"))
    )


# ----------------------------------------------------------------------
# Schema: the four columns exist with the right types
# ----------------------------------------------------------------------
@pytest.mark.parametrize("table_name", DOCUMENT_TABLES)
def test_document_declares_the_currency_columns(table_name: str) -> None:
    """Every AR/AP document stores currency, rate, total, and base value."""
    table = _table(table_name)
    for column_name in CURRENCY_COLUMNS:
        assert column_name in table.c, f"{table_name}.{column_name} tidak ada"
        assert table.c[column_name].nullable is False


@pytest.mark.parametrize("table_name", DOCUMENT_TABLES)
def test_currency_column_is_three_characters(table_name: str) -> None:
    """The currency is an ISO-4217 code, not free text."""
    column = _table(table_name).c.currency
    assert column.type.length == 3


@pytest.mark.parametrize("table_name", DOCUMENT_TABLES)
def test_money_and_rate_precision(table_name: str) -> None:
    """Rate keeps 6 decimals, money keeps 4; ``float`` is never involved."""
    table = _table(table_name)
    assert table.c.exchange_rate.type.precision == 18
    assert table.c.exchange_rate.type.scale == 6
    for column_name in ("total_amount", "amount_in_base_ccy"):
        assert table.c[column_name].type.precision == 18
        assert table.c[column_name].type.scale == 4


@pytest.mark.parametrize("table_name", DOCUMENT_TABLES)
def test_document_keeps_the_branch_company_foreign_key(table_name: str) -> None:
    """Declaring ``__table_args__`` must not drop the mixin's composite key."""
    table = _table(table_name)
    matches = [
        constraint
        for constraint in table.foreign_key_constraints
        if constraint.name == "fk_branch_scoped_branch_company"
    ]
    assert len(matches) == 1
    assert [column.name for column in matches[0].columns] == [
        "branch_id",
        "company_id",
    ]


# ----------------------------------------------------------------------
# Guards
# ----------------------------------------------------------------------
@pytest.mark.parametrize(("table_name", "prefix"), GUARD_PREFIXES)
def test_currency_guard_requires_three_characters(
    table_name: str, prefix: str
) -> None:
    assert _check(table_name, f"{prefix}_currency_code") == (
        "char_length(currency) = 3"
    )


@pytest.mark.parametrize(("table_name", "prefix"), GUARD_PREFIXES)
def test_rate_must_be_positive(table_name: str, prefix: str) -> None:
    assert _check(table_name, f"{prefix}_exchange_rate") == "exchange_rate > 0"


@pytest.mark.parametrize(("table_name", "prefix"), GUARD_PREFIXES)
def test_amounts_cannot_be_negative(table_name: str, prefix: str) -> None:
    assert _check(table_name, f"{prefix}_amounts") == (
        "total_amount >= 0 AND amount_in_base_ccy >= 0"
    )


@pytest.mark.parametrize(("table_name", "prefix"), GUARD_PREFIXES)
def test_postgres_ddl_emits_the_guards(table_name: str, prefix: str) -> None:
    ddl = _ddl(table_name)
    for suffix in ("currency_code", "exchange_rate", "amounts"):
        assert f"CONSTRAINT {prefix}_{suffix} CHECK" in ddl


def test_every_guard_reaches_the_migration() -> None:
    """A guard that exists only on the mapped class protects nothing."""
    sources = _migration_sources()
    missing = []
    for _table_name, prefix in GUARD_PREFIXES:
        for suffix in ("currency_code", "exchange_rate", "amounts"):
            name = f"{prefix}_{suffix}"
            if name not in sources:
                missing.append(name)
    assert missing == [], f"constraint belum ada di migrasi: {missing}"


def test_currency_columns_reach_the_migration() -> None:
    sources = _migration_sources()
    for column_name in CURRENCY_COLUMNS:
        assert f'"{column_name}"' in sources, (
            f"kolom {column_name} belum ada di migrasi"
        )


# ----------------------------------------------------------------------
# Pure conversion helper (same currency needs no database row)
# ----------------------------------------------------------------------
def test_same_currency_conversion_keeps_the_total() -> None:
    """Without a company the transaction currency is the functional one."""
    converted = ts.convert_document_total(None, Decimal("200"), "USD", None, DAY)
    assert isinstance(converted, ts.ConvertedAmount)
    assert converted.currency == "USD"
    assert converted.functional_currency == "USD"
    assert converted.exchange_rate == ts.ONE
    assert converted.amount == Decimal("200.0000")
    assert converted.amount_in_base_ccy == Decimal("200.0000")
    assert converted.is_identity is True


def test_currency_code_is_normalised() -> None:
    """Lower-case and padded input becomes an ISO-4217 code."""
    converted = ts.convert_document_total(None, Decimal("10"), " usd ", None, DAY)
    assert converted.currency == "USD"


def test_missing_currency_without_a_company_is_rejected() -> None:
    """There is nothing to fall back to when no functional currency is known."""
    with pytest.raises(ValueError, match="3 huruf"):
        ts.convert_document_total(None, Decimal("10"), "", None, DAY)


def test_invalid_currency_is_rejected() -> None:
    """A two-letter code would silently mis-state the document."""
    with pytest.raises(ValueError, match="3 huruf"):
        ts.convert_document_total(None, Decimal("10"), "US", None, DAY)


def test_negative_total_is_rejected() -> None:
    """The AR/AP amount never starts negative."""
    with pytest.raises(ValueError, match="tidak boleh negatif"):
        ts.convert_document_total(None, Decimal("-1"), "USD", None, DAY)


def test_total_is_rounded_to_money_precision() -> None:
    """The stored total uses the 4 decimals of ``Numeric(18, 4)``."""
    converted = ts.convert_document_total(
        None, Decimal("200.00005"), "USD", None, DAY
    )
    assert converted.amount == Decimal("200.0001")


def test_functional_currency_is_none_without_a_company() -> None:
    """No selected company means no functional currency to derive."""
    assert ts.functional_currency(None, None) is None


