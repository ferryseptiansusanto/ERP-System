"""Integration tests for PSAK 65 NCI, goodwill, snapshot, and statements.

The disposable database comes from ``tests/integration/conftest.py``. Each test
runs inside a transaction that is rolled back.

A small group is built in every test:

* ``PSK-A`` (parent) is wholly owned by the group and has 1 000 cash/equity;
* ``PSK-B`` is held at 80 %, has 600 cash, 500 equity, and 100 profit;
* ``PSK-A`` acquired ``PSK-B`` for 1 000 when the fair value of its net assets
  was 800, so goodwill is 360 and NCI is 20 %.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, DocumentStatus, GroupType
from model.company import Company
from model.consolidation import (
    Acquisition,
    ConsolidationSnapshot,
    Goodwill,
    NciCalculation,
)
from model.group import GroupMembership, ReportingGroup
from model.intercompany import IntercompanyTransaction
from modules.consolidation import period_closing_service as closing
from modules.consolidation import psak65_service as psak

PERIOD = "2026-03"
PERIOD_END = date(2026, 3, 31)
DAY = date(2026, 3, 15)
START = date(2026, 1, 1)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str) -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code="IDR")
    session.add(company)
    session.flush()
    return company


def _group(session, parent: Company) -> ReportingGroup:
    group = ReportingGroup(
        code=f"PSK-{parent.code}",
        name="Grup PSAK 65",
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
    parent: Company | None = None,
    pct: str = "100",
) -> None:
    session.add(
        GroupMembership(
            group_id=group.id,
            entity_id=entity.id,
            parent_entity_id=parent.id if parent is not None else None,
            ownership_pct=Decimal(pct),
            effective_from=START,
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


def _journal(
    session, company: Company, code: str, lines
) -> None:
    entry = JournalEntry(
        code=code,
        entry_date=DAY,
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


def _setup(session):
    """Build the parent, the 80 % subsidiary, and their opening journals."""
    alpha = _company(session, "PSK-A")
    beta = _company(session, "PSK-B")
    group = _group(session, alpha)
    _membership(session, group, alpha)
    _membership(session, group, beta, alpha, "80")

    alpha_cash = _account(session, alpha, "1100", AccountType.ASSET)
    alpha_equity = _account(session, alpha, "3100", AccountType.EQUITY)
    _journal(
        session,
        alpha,
        "PSK-JE-A",
        [(alpha_cash, "1000", "0"), (alpha_equity, "0", "1000")],
    )

    beta_cash = _account(session, beta, "1100", AccountType.ASSET)
    beta_equity = _account(session, beta, "3100", AccountType.EQUITY)
    beta_revenue = _account(session, beta, "4100", AccountType.REVENUE)
    _journal(
        session,
        beta,
        "PSK-JE-B",
        [
            (beta_cash, "600", "0"),
            (beta_equity, "0", "500"),
            (beta_revenue, "0", "100"),
        ],
    )

    acquisition = Acquisition(
        acquirer_entity_id=alpha.id,
        acquired_entity_id=beta.id,
        acquisition_date=START,
        purchase_price=Decimal("1000"),
        net_assets_fair_value=Decimal("800"),
        ownership_pct=Decimal("80"),
    )
    session.add(acquisition)
    session.flush()
    return group, alpha, beta, acquisition


def _row_count(session, model, *conditions) -> int:
    session.flush()
    stmt = select(func.count()).select_from(model).where(*conditions)
    return int(session.scalar(stmt) or 0)


# ----------------------------------------------------------------------
# NCI
# ----------------------------------------------------------------------
def test_group_nci_is_calculated_for_the_80_percent_member(db_session) -> None:
    """Only the subsidiary carries NCI; the parent is wholly owned."""
    session, _factory = db_session
    group, _alpha, beta, _acquisition = _setup(session)

    result = psak.calculate_group_nci(session, group.id, PERIOD)

    assert result.member_count == 1
    record = result.members[0]
    assert record.entity_id == beta.id
    assert record.effective_pct == Decimal("80.000")
    assert record.nci_pct == Decimal("20.000")
    assert record.net_profit == Decimal("100.0000")
    assert record.equity == Decimal("600.0000")
    assert record.nci_profit_share == Decimal("20.0000")
    assert record.nci_equity_share == Decimal("120.0000")
    assert result.total_profit_share == Decimal("20.0000")
    assert result.total_equity_share == Decimal("120.0000")

    session.flush()
    rows = session.scalars(select(NciCalculation)).all()
    assert len(rows) == 1
    assert rows[0].entity_id == beta.id
    assert rows[0].nci_pct == Decimal("20.000")
    assert rows[0].nci_profit_share == Decimal("20.0000")
    assert rows[0].nci_equity_share == Decimal("120.0000")


def test_calculate_nci_is_idempotent_and_skips_100_percent(db_session) -> None:
    """A second run updates the row; a wholly owned member has no row."""
    session, _factory = db_session
    group, alpha, beta, _acquisition = _setup(session)

    parent = psak.calculate_nci(session, group.id, alpha.id, PERIOD)
    first = psak.calculate_nci(session, group.id, beta.id, PERIOD)
    second = psak.calculate_nci(session, group.id, beta.id, PERIOD)

    assert parent.nci_pct == Decimal("0.000")
    assert first.nci_equity_share == second.nci_equity_share
    assert _row_count(
        session, NciCalculation, NciCalculation.entity_id == alpha.id
    ) == 0
    assert _row_count(
        session, NciCalculation, NciCalculation.entity_id == beta.id
    ) == 1


# ----------------------------------------------------------------------
# Goodwill
# ----------------------------------------------------------------------
def test_goodwill_is_calculated_and_persisted(db_session) -> None:
    """1 000 price vs 800 fair value at 80 % -> 360 goodwill."""
    session, _factory = db_session
    group, _alpha, _beta, acquisition = _setup(session)

    record = psak.calculate_goodwill(session, acquisition.id)

    assert record.group_id == group.id
    assert record.goodwill_amount == Decimal("360.0000")
    assert record.bargain_gain == Decimal("0.0000")
    assert record.carrying_amount == Decimal("360.0000")
    assert record.persisted is True
    session.flush()
    rows = session.scalars(select(Goodwill)).all()
    assert len(rows) == 1
    assert rows[0].group_id == group.id
    assert rows[0].initial_amount == Decimal("360.0000")
    assert rows[0].accumulated_impairment == Decimal("0.0000")

    # A second run updates the same row.
    again = psak.calculate_goodwill(session, acquisition.id, group.id)
    assert again.carrying_amount == Decimal("360.0000")
    assert _row_count(session, Goodwill) == 1


def test_group_goodwill_aggregates_the_perimeter(db_session) -> None:
    """The group report totals every acquisition of a member."""
    session, _factory = db_session
    group, _alpha, _beta, _acquisition = _setup(session)

    result = psak.calculate_group_goodwill(session, group.id, PERIOD)

    assert result.count == 1
    assert result.total_carrying == Decimal("360.0000")
    assert result.total_bargain_gain == Decimal("0.0000")
    assert result.records[0].ownership_pct == Decimal("80.000")


def test_a_bargain_purchase_removes_stale_goodwill(db_session) -> None:
    """A price below the acquired share produces a gain, not goodwill."""
    session, _factory = db_session
    group, _alpha, _beta, acquisition = _setup(session)
    psak.calculate_goodwill(session, acquisition.id)
    session.flush()

    acquisition.purchase_price = Decimal("500")
    session.flush()
    record = psak.calculate_goodwill(session, acquisition.id, group.id)

    assert record.goodwill_amount == Decimal("0.0000")
    assert record.bargain_gain == Decimal("140.0000")
    assert record.carrying_amount == Decimal("0.0000")
    assert _row_count(session, Goodwill) == 0


# ----------------------------------------------------------------------
# Closing + snapshot
# ----------------------------------------------------------------------
def test_group_closing_persists_nci_goodwill_and_snapshot(db_session) -> None:
    """Closing runs every PSAK 65 step before freezing the snapshots."""
    session, _factory = db_session
    group, alpha, beta, _acquisition = _setup(session)
    closing.close_entity_period(session, alpha.id, PERIOD)
    closing.close_entity_period(session, beta.id, PERIOD)

    result = closing.close_group_period(session, group.id, PERIOD)

    assert result.closing.status is closing.ClosingStatus.CLOSED
    assert result.member_count == 2
    assert result.nci is not None
    assert result.nci.member_count == 1
    assert result.nci.total_equity_share == Decimal("120.0000")
    assert result.goodwill is not None
    assert result.goodwill.total_carrying == Decimal("360.0000")

    session.flush()
    assert _row_count(session, NciCalculation) == 1
    assert _row_count(session, Goodwill) == 1
    assert _row_count(session, ConsolidationSnapshot) == 2
    snapshot = session.scalars(
        select(ConsolidationSnapshot).where(
            ConsolidationSnapshot.entity_id == beta.id
        )
    ).first()
    assert snapshot is not None
    assert snapshot.effective_pct == Decimal("80.000")


# ----------------------------------------------------------------------
# Consolidated statement
# ----------------------------------------------------------------------
def test_consolidated_statement_reports_nci_and_goodwill(db_session) -> None:
    """The PSAK 65 statement combines translation, NCI, and goodwill."""
    session, _factory = db_session
    group, _alpha, _beta, _acquisition = _setup(session)

    statement = psak.build_consolidated_statement(session, group.id, PERIOD)

    assert statement.reporting_currency == "IDR"
    assert statement.member_count == 2
    assert statement.nci.member_count == 1
    assert statement.nci.total_profit_share == Decimal("20.0000")
    assert statement.nci.total_equity_share == Decimal("120.0000")
    assert statement.goodwill.total_carrying == Decimal("360.0000")

    income = statement.income_statement
    assert income.net_income == Decimal("100.0000")
    assert income.net_income_attributable_to_nci == Decimal("20.0000")
    assert income.net_income_attributable_to_owners == Decimal("80.0000")

    balance = statement.balance_sheet
    assert balance.goodwill_amount == Decimal("360.0000")
    assert balance.non_controlling_interest == Decimal("120.0000")
    assert balance.total_assets == Decimal("1960.0000")
    assert balance.total_liabilities == Decimal("0.0000")
    assert balance.total_equity == Decimal("1600.0000")
    assert balance.equity_attributable_to_owners == Decimal("1480.0000")
    assert balance.balance_difference == Decimal("360.0000")
    assert any(line.code == psak.GOODWILL_LINE for line in balance.assets)

    session.flush()
    assert _row_count(session, NciCalculation) == 1
    assert _row_count(session, Goodwill) == 1


def test_an_unbalanced_intercompany_blocks_the_statement(db_session) -> None:
    """The reconciliation gate runs before NCI/goodwill are persisted."""
    session, _factory = db_session
    group, alpha, beta, _acquisition = _setup(session)
    session.add(
        IntercompanyTransaction(
            group_id=group.id,
            from_entity_id=beta.id,
            to_entity_id=alpha.id,
            transaction_date=DAY,
            doc_type="INVOICE",
            doc_number="PSK-IC-1",
            amount=Decimal("1000"),
            currency="IDR",
            amount_in_group_ccy=Decimal("1000"),
        )
    )
    session.add(
        IntercompanyTransaction(
            group_id=group.id,
            from_entity_id=alpha.id,
            to_entity_id=beta.id,
            transaction_date=DAY,
            doc_type="INVOICE",
            doc_number="PSK-IC-1",
            amount=Decimal("900"),
            currency="IDR",
            amount_in_group_ccy=Decimal("900"),
        )
    )
    session.flush()

    with pytest.raises(ValueError, match="belum seimbang"):
        psak.build_consolidated_statement(session, group.id, PERIOD)

    assert _row_count(session, NciCalculation) == 0
    assert _row_count(session, Goodwill) == 0


