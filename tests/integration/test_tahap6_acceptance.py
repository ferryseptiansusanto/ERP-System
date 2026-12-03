"""Tahap 6 acceptance tests — the two completion criteria from the roadmap.

1. **Group closing is rejected while one member entity is still ``OPEN``.**
   The group row and snapshots must not be written.
2. **Ownership and balances are frozen permanently when the group closes.**
   The ``consolidation_snapshots`` rows survive the closing session, keep the
   effective ownership, and store the translated balances.

These are integration tests because both criteria depend on real PostgreSQL
rows. The disposable database and the rolled-back transaction come from
``tests/integration/conftest.py``.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, ClosingStatus, DocumentStatus, GroupType
from model.company import Company
from model.consolidation import ConsolidationSnapshot, PeriodClosing
from model.group import GroupMembership, ReportingGroup
from modules.consolidation import period_closing_service as svc
from modules.consolidation import translation_service as ts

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
        code=f"T6-{parent.code}",
        name="Grup Tahap 6",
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


def _journal(session, company: Company, code: str, lines) -> None:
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


def _group_with_members(session):
    """Parent (100 %) + subsidiary (80 %), both with ledger balances."""
    alpha = _company(session, "T6-A")
    beta = _company(session, "T6-B")
    group = _group(session, alpha)
    _membership(session, group, alpha)
    _membership(session, group, beta, alpha, "80")

    alpha_cash = _account(session, alpha, "1100", AccountType.ASSET)
    alpha_equity = _account(session, alpha, "3100", AccountType.EQUITY)
    _journal(
        session,
        alpha,
        "T6-JE-A",
        [(alpha_cash, "1000", "0"), (alpha_equity, "0", "1000")],
    )

    beta_cash = _account(session, beta, "1100", AccountType.ASSET)
    beta_equity = _account(session, beta, "3100", AccountType.EQUITY)
    beta_revenue = _account(session, beta, "4100", AccountType.REVENUE)
    _journal(
        session,
        beta,
        "T6-JE-B",
        [
            (beta_cash, "600", "0"),
            (beta_equity, "0", "500"),
            (beta_revenue, "0", "100"),
        ],
    )
    return group, alpha, beta


def _count(session, model, *conditions) -> int:
    session.expire_all()
    stmt = select(func.count()).select_from(model).where(*conditions)
    return int(session.scalar(stmt) or 0)


def _snapshot_for(session, entity_id: UUID) -> ConsolidationSnapshot | None:
    return session.scalars(
        select(ConsolidationSnapshot).where(
            ConsolidationSnapshot.entity_id == entity_id
        )
    ).first()


# ----------------------------------------------------------------------
# Criterion 1 — an OPEN member blocks the group closing
# ----------------------------------------------------------------------
def test_group_closing_is_rejected_while_a_member_is_open(
    db_session, session_scope_factory
) -> None:
    """Only the parent is closed; the 80 % subsidiary stays OPEN."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)

    with session_scope_factory(factory) as work:
        svc.close_entity_period(work, alpha.id, PERIOD)

    with pytest.raises(ValueError, match="belum CLOSED") as raised:
        with session_scope_factory(factory) as work:
            svc.close_group_period(work, group.id, PERIOD)

    message = str(raised.value)
    assert beta.code in message
    assert "(OPEN)" in message

    session.expire_all()
    assert svc.period_status(
        session, svc.SCOPE_GROUP, group.id, PERIOD
    ) is ClosingStatus.OPEN
    assert svc.period_status(
        session, svc.SCOPE_ENTITY, alpha.id, PERIOD
    ) is ClosingStatus.CLOSED
    assert _count(
        session,
        PeriodClosing,
        PeriodClosing.scope_type == svc.SCOPE_GROUP,
        PeriodClosing.scope_id == group.id,
    ) == 0
    assert _count(
        session,
        ConsolidationSnapshot,
        ConsolidationSnapshot.group_id == group.id,
    ) == 0


# ----------------------------------------------------------------------
# Criterion 2 — ownership and balances are frozen permanently
# ----------------------------------------------------------------------
def test_group_closing_persists_ownership_and_balances(
    db_session, session_scope_factory
) -> None:
    """Closing all members freezes two snapshots that survive the session."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)

    for entity in (alpha, beta):
        with session_scope_factory(factory) as work:
            svc.close_entity_period(work, entity.id, PERIOD)

    with session_scope_factory(factory) as work:
        result = svc.close_group_period(work, group.id, PERIOD)
    assert result.member_count == 2

    # A fresh session sees the committed closing row and snapshots.
    probe = factory()
    try:
        closing = probe.scalars(
            select(PeriodClosing).where(
                PeriodClosing.scope_type == svc.SCOPE_GROUP,
                PeriodClosing.scope_id == group.id,
                PeriodClosing.period == PERIOD,
            )
        ).first()
        assert closing is not None
        assert closing.status is ClosingStatus.CLOSED

        snapshots = probe.scalars(
            select(ConsolidationSnapshot).where(
                ConsolidationSnapshot.group_id == group.id,
                ConsolidationSnapshot.period == PERIOD,
            )
        ).all()
        assert len(snapshots) == 2
        by_entity = {snapshot.entity_id: snapshot for snapshot in snapshots}
        assert set(by_entity) == {alpha.id, beta.id}
        assert by_entity[alpha.id].effective_pct == Decimal("100.000")
        assert by_entity[beta.id].effective_pct == Decimal("80.000")

        beta_balances = by_entity[beta.id].balances
        assert beta_balances["1100"] == "600.0000"
        assert beta_balances["3100"] == "500.0000"
        assert beta_balances["4100"] == "100.0000"
        assert beta_balances[ts.TRANSLATION_RESERVE_ACCOUNT] == "100.0000"
        assert all(isinstance(value, str) for value in beta_balances.values())
        beta_snapshot_id = by_entity[beta.id].id
    finally:
        probe.close()

    # Re-running the closing must not duplicate or rewrite the frozen rows.
    with session_scope_factory(factory) as work:
        again = svc.close_group_period(work, group.id, PERIOD)
    assert again.member_count == 2

    probe = factory()
    try:
        assert _count(
            probe,
            ConsolidationSnapshot,
            ConsolidationSnapshot.group_id == group.id,
        ) == 2
        frozen = _snapshot_for(probe, beta.id)
        assert frozen is not None
        assert frozen.id == beta_snapshot_id
        assert frozen.effective_pct == Decimal("80.000")
        assert frozen.balances["1100"] == "600.0000"
        assert frozen.balances["4100"] == "100.0000"
    finally:
        probe.close()

