"""Integration tests for the multi-currency translation engine.

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* the trial balance is read from real ``journal_entries`` / ``journal_entry_lines``
  rows, and ``DRAFT`` entries are ignored,
* ``ExchangeRate`` rows drive the three rate families, and a missing rate is a
  clear error,
* the translation reserve is produced from real PostgreSQL data,
* recording an intercompany amount uses the rate of its transaction date,
* the ``UNIQUE`` guard on ``exchange_rates`` is enforced by PostgreSQL.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, DocumentStatus, GroupType, TranslationType
from model.company import Company
from model.consolidation import ExchangeRate
from model.group import ReportingGroup
from modules.consolidation import translation_service as ts

PERIOD = "2026-03"
PERIOD_END = date(2026, 3, 31)


# ----------------------------------------------------------------------
# Fixtures as plain helpers (no factory_boy usage exists in this repo yet)
# ----------------------------------------------------------------------
def _company(session, code: str, currency: str) -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code=currency)
    session.add(company)
    session.flush()
    return company


def _group(session, parent: Company, currency: str = "IDR") -> ReportingGroup:
    group = ReportingGroup(
        code=f"TR-{parent.code}",
        name="Grup Translasi",
        group_type=GroupType.LEGAL,
        parent_entity_id=parent.id,
        reporting_currency=currency,
    )
    session.add(group)
    session.flush()
    return group


def _rate(
    session,
    rate_date: date,
    rate_type: TranslationType,
    value: str,
    from_currency: str = "USD",
    to_currency: str = "IDR",
) -> ExchangeRate:
    rate = ExchangeRate(
        from_currency=from_currency,
        to_currency=to_currency,
        rate=Decimal(value),
        rate_date=rate_date,
        rate_type=rate_type,
    )
    session.add(rate)
    session.flush()
    return rate


def _rates(session, rate_date: date) -> None:
    """Closing 2.0, average 1.8, historical 1.5 for USD -> IDR."""
    _rate(session, rate_date, TranslationType.CLOSING, "2")
    _rate(session, rate_date, TranslationType.AVERAGE, "1.8")
    _rate(session, rate_date, TranslationType.HISTORICAL, "1.5")


def _account(
    session, company: Company, code: str, account_type: AccountType
) -> ChartOfAccounts:
    account = ChartOfAccounts(
        company_id=company.id,
        code=code,
        name=f"Akun {code}",
        account_type=account_type,
    )
    session.add(account)
    session.flush()
    return account


def _journal(
    session,
    company: Company,
    code: str,
    entry_date: date,
    lines,
    status: DocumentStatus = DocumentStatus.APPROVED,
) -> JournalEntry:
    """Add one journal with ``(account, debit, credit)`` lines."""
    entry = JournalEntry(
        code=code,
        entry_date=entry_date,
        status=status,
        company_id=company.id,
    )
    session.add(entry)
    session.flush()
    for account, debit, credit in lines:
        session.add(
            JournalEntryLine(
                journal_entry_id=entry.id,
                account_id=account.id,
                debit=Decimal(debit),
                credit=Decimal(credit),
            )
        )
    session.flush()
    return entry


def _trial_balance(session, company: Company) -> dict[str, ChartOfAccounts]:
    """The five accounts used by the translation scenario."""
    return {
        "cash": _account(session, company, "1100", AccountType.ASSET),
        "loan": _account(session, company, "2100", AccountType.LIABILITY),
        "capital": _account(session, company, "3100", AccountType.EQUITY),
        "revenue": _account(session, company, "4100", AccountType.REVENUE),
        "expense": _account(session, company, "5100", AccountType.EXPENSE),
    }


def _post_main_journals(session, company: Company, accounts) -> None:
    """Cash 1 000, loan 400, capital 500, revenue 200, expense 100 (USD)."""
    _journal(
        session,
        company,
        "TR-JE-1",
        PERIOD_END,
        [
            (accounts["cash"], "1000", "0"),
            (accounts["loan"], "0", "400"),
            (accounts["capital"], "0", "500"),
            (accounts["revenue"], "0", "100"),
        ],
    )
    _journal(
        session,
        company,
        "TR-JE-2",
        PERIOD_END,
        [
            (accounts["expense"], "100", "0"),
            (accounts["revenue"], "0", "100"),
        ],
    )


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------
def test_translate_entity_uses_three_rates_and_books_the_reserve(db_session) -> None:
    """A real trial balance is translated and the reserve lands in equity."""
    session, _factory = db_session
    usd = _company(session, "TR-USD", "USD")
    idr = _company(session, "TR-IDR", "IDR")
    group = _group(session, idr)
    _rates(session, PERIOD_END)
    accounts = _trial_balance(session, usd)
    _post_main_journals(session, usd, accounts)

    result = ts.translate_entity(session, usd.id, group.id, PERIOD)

    assert result.entity_currency == "USD"
    assert result.reporting_currency == "IDR"
    assert result.is_identity is False
    assert result.rates.closing == Decimal("2")
    assert result.rates.average == Decimal("1.8")
    assert result.rates.historical == Decimal("1.5")

    # Balance sheet at closing rate, equity at historical, P&L at average.
    assert result.balance_sheet["1100"] == Decimal("2000.0000")
    assert result.balance_sheet["2100"] == Decimal("800.0000")
    assert result.equity["3100"] == Decimal("750.0000")
    assert result.income_statement["4100"] == Decimal("360.0000")
    assert result.income_statement["5100"] == Decimal("180.0000")

    # 2 000 assets - 800 liabilities - 750 equity = 450 translation reserve.
    assert result.total_assets == Decimal("2000.0000")
    assert result.total_liabilities == Decimal("800.0000")
    assert result.total_equity == Decimal("750.0000")
    assert result.translation_reserve == Decimal("450.0000")


def test_same_currency_entity_needs_no_rate_rows(db_session) -> None:
    """Functional == reporting currency is the identity translation."""
    session, _factory = db_session
    idr = _company(session, "TR-IDR2", "IDR")
    group = _group(session, idr)
    cash = _account(session, idr, "1100", AccountType.ASSET)
    capital = _account(session, idr, "3100", AccountType.EQUITY)
    _journal(
        session,
        idr,
        "TR-JE-IDR",
        PERIOD_END,
        [(cash, "1000", "0"), (capital, "0", "1000")],
    )

    result = ts.translate_entity(session, idr.id, group.id, PERIOD)

    assert result.is_identity is True
    assert result.rates.as_dict() == {
        "CLOSING": ts.ONE,
        "AVERAGE": ts.ONE,
        "HISTORICAL": ts.ONE,
    }
    assert result.balance_sheet["1100"] == Decimal("1000.0000")
    assert result.equity["3100"] == Decimal("1000.0000")
    assert result.translation_reserve == ts.ZERO


# ----------------------------------------------------------------------
# Edge cases
# ----------------------------------------------------------------------
def test_draft_journals_are_ignored(db_session) -> None:
    """A draft is not part of the ledger yet."""
    session, _factory = db_session
    usd = _company(session, "TR-USD3", "USD")
    idr = _company(session, "TR-IDR3", "IDR")
    group = _group(session, idr)
    _rates(session, PERIOD_END)
    accounts = _trial_balance(session, usd)
    _post_main_journals(session, usd, accounts)
    _journal(
        session,
        usd,
        "TR-JE-DRAFT",
        PERIOD_END,
        [(accounts["cash"], "9999", "0")],
        status=DocumentStatus.DRAFT,
    )

    result = ts.translate_entity(session, usd.id, group.id, PERIOD)
    assert result.balance_sheet["1100"] == Decimal("2000.0000")


def test_another_company_never_leaks_into_the_balance(db_session) -> None:
    """The trial balance is scoped to the entity being translated."""
    session, _factory = db_session
    usd = _company(session, "TR-USD4", "USD")
    other = _company(session, "TR-OTH", "USD")
    idr = _company(session, "TR-IDR4", "IDR")
    group = _group(session, idr)
    _rates(session, PERIOD_END)
    accounts = _trial_balance(session, usd)
    _post_main_journals(session, usd, accounts)
    other_account = _account(session, other, "1100", AccountType.ASSET)
    _journal(
        session, other, "TR-JE-OTHER", PERIOD_END, [(other_account, "5000", "0")]
    )

    result = ts.translate_entity(session, usd.id, group.id, PERIOD)
    assert result.balance_sheet["1100"] == Decimal("2000.0000")


# ----------------------------------------------------------------------
# Negative cases
# ----------------------------------------------------------------------
def test_missing_required_rate_is_reported_clearly(db_session) -> None:
    """Nothing falls back to another date or another rate family."""
    session, _factory = db_session
    usd = _company(session, "TR-USD5", "USD")
    idr = _company(session, "TR-IDR5", "IDR")
    group = _group(session, idr)
    _rate(session, PERIOD_END, TranslationType.CLOSING, "2")
    _rate(session, PERIOD_END, TranslationType.AVERAGE, "1.8")
    accounts = _trial_balance(session, usd)
    _journal(
        session,
        usd,
        "TR-JE-NOHIST",
        PERIOD_END,
        [
            (accounts["cash"], "1000", "0"),
            (accounts["capital"], "0", "1000"),
        ],
    )

    with pytest.raises(ValueError, match="belum tersedia") as raised:
        ts.translate_entity(session, usd.id, group.id, PERIOD)
    assert "HISTORICAL" in str(raised.value)


def test_unknown_entity_or_group_is_rejected(db_session) -> None:
    """A wrong id is a user-facing error, not an empty report."""
    session, _factory = db_session
    idr = _company(session, "TR-IDR6", "IDR")
    group = _group(session, idr)

    with pytest.raises(ValueError, match="Entitas tidak ditemukan"):
        ts.translate_entity(session, uuid4(), group.id, PERIOD)
    with pytest.raises(ValueError, match="Grup konsolidasi tidak ditemukan"):
        ts.translate_entity(session, idr.id, uuid4(), PERIOD)


# ----------------------------------------------------------------------
# Transaction conversion and the natural key
# ----------------------------------------------------------------------
def test_convert_to_group_currency_uses_the_transaction_date(db_session) -> None:
    """A transaction is translated with the rate in force on its own date."""
    session, _factory = db_session
    idr = _company(session, "TR-IDR7", "IDR")
    group = _group(session, idr)
    _rate(session, date(2026, 3, 10), TranslationType.CLOSING, "15500")

    converted = ts.convert_to_group_currency(
        session, Decimal("100"), "USD", group.id, date(2026, 3, 10)
    )
    assert converted == Decimal("1550000.0000")

    # Same currency needs no row, and an unknown date must not borrow a rate.
    assert ts.convert_to_group_currency(
        session, Decimal("10"), "IDR", group.id, date(2026, 3, 11)
    ) == Decimal("10.0000")
    with pytest.raises(ValueError, match="belum tersedia"):
        ts.convert_to_group_currency(
            session, Decimal("100"), "USD", group.id, date(2026, 3, 11)
        )


def test_exchange_rate_natural_key_is_enforced(db_session) -> None:
    """PostgreSQL rejects a second rate for the same pair/date/purpose."""
    session, _factory = db_session
    _rate(session, PERIOD_END, TranslationType.CLOSING, "2")
    with pytest.raises(IntegrityError):
        _rate(session, PERIOD_END, TranslationType.CLOSING, "2.1")
    session.rollback()


def test_exchange_rate_must_be_positive(db_session) -> None:
    """The database refuses a zero rate."""
    session, _factory = db_session
    with pytest.raises(IntegrityError):
        _rate(session, PERIOD_END, TranslationType.CLOSING, "0")
    session.rollback()


