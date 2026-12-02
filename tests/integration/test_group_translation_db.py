"""Integration tests for consolidated (group-level) translation.

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* every member whose ``group_memberships`` row overlaps the period is translated
  with its own closing/average/historical rates and aggregated,
* a member whose membership starts after the period is excluded,
* the difference between aggregated assets, liabilities, and equity becomes the
  translation reserve inside equity, and the consolidated sheet balances,
* a missing rate names the entity that needs it,
* a group with no active member is rejected.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, DocumentStatus, GroupType, TranslationType
from model.company import Company
from model.consolidation import ExchangeRate
from model.group import GroupMembership, ReportingGroup
from modules.consolidation import translation_service as ts

PERIOD = "2026-03"
PERIOD_END = date(2026, 3, 31)
START = date(2026, 1, 1)
FUTURE_START = date(2027, 1, 1)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str, currency: str = "IDR") -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code=currency)
    session.add(company)
    session.flush()
    return company


def _group(session, parent: Company, code: str = "GT-GRP") -> ReportingGroup:
    group = ReportingGroup(
        code=code,
        name="Grup Translasi",
        group_type=GroupType.LEGAL,
        parent_entity_id=parent.id,
        reporting_currency="IDR",
    )
    session.add(group)
    session.flush()
    return group


def _membership(
    session,
    group: ReportingGroup,
    entity: Company,
    parent: Company | None,
    pct: str = "100",
    start: date = START,
) -> None:
    session.add(
        GroupMembership(
            group_id=group.id,
            entity_id=entity.id,
            parent_entity_id=parent.id if parent is not None else None,
            ownership_pct=Decimal(pct),
            effective_from=start,
        )
    )
    session.flush()


def _rates(session, rate_date: date = PERIOD_END) -> None:
    """Closing 2.0, average 1.8, historical 1.5 for USD -> IDR."""
    for rate_type, value in (
        (TranslationType.CLOSING, "2"),
        (TranslationType.AVERAGE, "1.8"),
        (TranslationType.HISTORICAL, "1.5"),
    ):
        session.add(
            ExchangeRate(
                from_currency="USD",
                to_currency="IDR",
                rate=Decimal(value),
                rate_date=rate_date,
                rate_type=rate_type,
            )
        )
    session.flush()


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


def _journal(session, company: Company, code: str, lines) -> None:
    entry = JournalEntry(
        code=code,
        entry_date=PERIOD_END,
        status=DocumentStatus.APPROVED,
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


def _post_usd_trial_balance(session, company: Company) -> None:
    """Cash 1 000, loan 400, capital 500, revenue 200, expense 100 (USD)."""
    cash = _account(session, company, "1100", AccountType.ASSET)
    loan = _account(session, company, "2100", AccountType.LIABILITY)
    capital = _account(session, company, "3100", AccountType.EQUITY)
    revenue = _account(session, company, "4100", AccountType.REVENUE)
    expense = _account(session, company, "5100", AccountType.EXPENSE)
    _journal(
        session,
        company,
        f"GT-JE-{company.code}-1",
        [
            (cash, "1000", "0"),
            (loan, "0", "400"),
            (capital, "0", "500"),
            (revenue, "0", "100"),
        ],
    )
    _journal(
        session,
        company,
        f"GT-JE-{company.code}-2",
        [(expense, "100", "0"), (revenue, "0", "100")],
    )


def _post_idr_trial_balance(session, company: Company) -> None:
    """Cash 500, loan 100, capital 400 (IDR)."""
    cash = _account(session, company, "1100", AccountType.ASSET)
    loan = _account(session, company, "2100", AccountType.LIABILITY)
    capital = _account(session, company, "3100", AccountType.EQUITY)
    _journal(
        session,
        company,
        f"GT-JE-{company.code}-1",
        [(cash, "500", "0"), (loan, "0", "100"), (capital, "0", "400")],
    )


def _scenario(session):
    """Group of an IDR parent, a USD subsidiary 80 %, and a 2027 member."""
    usd = _company(session, "GT-USD", "USD")
    idr = _company(session, "GT-IDR", "IDR")
    future = _company(session, "GT-FUT", "USD")
    group = _group(session, idr)
    _membership(session, group, idr, None)
    _membership(session, group, usd, idr, "80")
    _membership(session, group, future, idr, "60", start=FUTURE_START)
    return group, usd, idr, future


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------
def test_translate_group_consolidates_every_active_member(db_session) -> None:
    """USD + IDR members are translated and aggregated into one report."""
    session, _factory = db_session
    group, usd, idr, future = _scenario(session)
    _rates(session)
    _post_usd_trial_balance(session, usd)
    _post_idr_trial_balance(session, idr)
    # A journal of the future member must not leak into this period.
    future_cash = _account(session, future, "1100", AccountType.ASSET)
    _journal(
        session, future, f"GT-JE-{future.code}-1", [(future_cash, "9000", "0")]
    )

    result = ts.translate_group(session, group.id, PERIOD)

    assert result.group_id == group.id
    assert result.reporting_currency == "IDR"
    assert result.period == PERIOD
    assert result.member_count == 2
    assert {member.entity_code for member in result.members} == {
        "GT-IDR",
        "GT-USD",
    }
    assert result.member(future.id) is None

    # USD member: 1 000 x 2 etc.; IDR member keeps its numbers; codes merge.
    assert result.balance_sheet["1100"] == Decimal("2500.0000")
    assert result.balance_sheet["2100"] == Decimal("900.0000")
    assert result.equity["3100"] == Decimal("1150.0000")
    assert result.income_statement["4100"] == Decimal("360.0000")
    assert result.income_statement["5100"] == Decimal("180.0000")

    assert result.total_assets == Decimal("2500.0000")
    assert result.total_liabilities == Decimal("900.0000")
    assert result.total_equity == Decimal("1150.0000")
    assert result.net_income == Decimal("180.0000")

    # 2 500 - 900 - 1 150 = 450 goes to a separate equity line.
    assert result.translation_reserve == Decimal("450.0000")
    assert result.total_equity_with_reserve == Decimal("1600.0000")
    assert result.balance_difference == ts.ZERO
    assert result.equity_section[ts.TRANSLATION_RESERVE_ACCOUNT] == Decimal(
        "450.0000"
    )
    assert ts.TRANSLATION_RESERVE_ACCOUNT not in result.income_statement

    usd_member = result.member(usd.id)
    assert usd_member is not None
    assert usd_member.entity_currency == "USD"
    assert usd_member.result.rates.as_dict() == {
        "CLOSING": Decimal("2"),
        "AVERAGE": Decimal("1.8"),
        "HISTORICAL": Decimal("1.5"),
    }
    assert usd_member.translation_reserve == Decimal("450.0000")
    assert result.member(idr.id).result.is_identity is True


def test_same_currency_group_needs_no_rate_rows(db_session) -> None:
    """Only IDR members: identity translation, zero reserve."""
    session, _factory = db_session
    parent = _company(session, "GT-PARENT5", "IDR")
    group = _group(session, parent, code="GT-GRP5")
    _membership(session, group, parent, None)
    _post_idr_trial_balance(session, parent)

    result = ts.translate_group(session, group.id, PERIOD)

    assert result.member_count == 1
    assert result.total_assets == Decimal("500.0000")
    assert result.total_liabilities == Decimal("100.0000")
    assert result.total_equity == Decimal("400.0000")
    assert result.translation_reserve == ts.ZERO
    assert result.balance_difference == ts.ZERO


# ----------------------------------------------------------------------
# Negative cases
# ----------------------------------------------------------------------
def test_group_without_a_member_in_the_period_is_rejected(db_session) -> None:
    """A membership that starts next year does not count for this period."""
    session, _factory = db_session
    only_future = _company(session, "GT-ONLY-FUT", "USD")
    parent = _company(session, "GT-PARENT", "IDR")
    group = _group(session, parent, code="GT-GRP2")
    _membership(session, group, only_future, parent, start=FUTURE_START)

    with pytest.raises(ValueError, match="belum punya anggota aktif"):
        ts.translate_group(session, group.id, PERIOD)


def test_unknown_or_inactive_group_is_rejected(db_session) -> None:
    session, _factory = db_session
    parent = _company(session, "GT-PARENT2", "IDR")
    group = _group(session, parent, code="GT-GRP3")
    _membership(session, group, parent, None)
    group.is_active = False
    session.flush()

    with pytest.raises(ValueError, match="tidak ditemukan atau tidak aktif"):
        ts.translate_group(session, group.id, PERIOD)
    with pytest.raises(ValueError, match="tidak ditemukan atau tidak aktif"):
        ts.translate_group(session, uuid4(), PERIOD)


def test_missing_rate_names_the_entity(db_session) -> None:
    """A missing historical rate is reported with the entity that needs it."""
    session, _factory = db_session
    parent = _company(session, "GT-PARENT4", "IDR")
    usd = _company(session, "GT-USD4", "USD")
    group = _group(session, parent, code="GT-GRP4")
    _membership(session, group, parent, None)
    _membership(session, group, usd, parent)
    for rate_type, value in (
        (TranslationType.CLOSING, "2"),
        (TranslationType.AVERAGE, "1.8"),
    ):
        session.add(
            ExchangeRate(
                from_currency="USD",
                to_currency="IDR",
                rate=Decimal(value),
                rate_date=PERIOD_END,
                rate_type=rate_type,
            )
        )
    session.flush()
    cash = _account(session, usd, "1100", AccountType.ASSET)
    capital = _account(session, usd, "3100", AccountType.EQUITY)
    _journal(
        session,
        usd,
        f"GT-JE-{usd.code}-1",
        [(cash, "1000", "0"), (capital, "0", "1000")],
    )

    with pytest.raises(ValueError) as raised:
        ts.translate_group(session, group.id, PERIOD)
    message = str(raised.value)
    assert "GT-USD4" in message
    assert "HISTORICAL" in message


