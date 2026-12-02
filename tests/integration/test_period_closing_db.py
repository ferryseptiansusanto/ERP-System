"""Integration tests for the two-level period closing and snapshot storage.

The disposable database comes from ``tests/integration/conftest.py``; every test
runs inside a transaction that is rolled back.

Covered here (things the pure unit tests cannot prove):

* closing an entity writes ``period_closings`` with status ``CLOSED``,
* a draft journal or draft document blocks the closing and leaves no row,
* ``CLOSED`` accepts only adjustment journals; ``LOCKED`` accepts nothing,
* a group cannot close while one member entity is still ``OPEN`` — the error
  names that entity,
* a successful group close freezes one snapshot per member with the effective
  ownership and the translated balances, and re-running it is a no-op,
* an unbalanced intercompany pair blocks the group close,
* a restatement targets the next open period.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, ClosingStatus, DocumentStatus, GroupType
from model.company import Company
from model.consolidation import ConsolidationSnapshot, PeriodClosing
from model.group import GroupMembership, ReportingGroup
from model.intercompany import IntercompanyTransaction
from model.master_data import Partner
from model.sales import Quotation
from modules.consolidation import period_closing_service as svc
from modules.consolidation import translation_service as ts

PERIOD = "2026-03"
NEXT_PERIOD = "2026-04"
PERIOD_END = date(2026, 3, 31)
DAY = date(2026, 3, 15)
START = date(2026, 1, 1)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str, currency: str = "IDR") -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code=currency)
    session.add(company)
    session.flush()
    return company


def _group(session, parent: Company) -> ReportingGroup:
    group = ReportingGroup(
        code=f"PC-{parent.code}",
        name="Grup Closing",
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
    session,
    company: Company,
    code: str,
    lines,
    *,
    status: DocumentStatus = DocumentStatus.APPROVED,
) -> JournalEntry:
    entry = JournalEntry(
        code=code,
        entry_date=DAY,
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


def _partner(session, code: str) -> Partner:
    partner = Partner(code=code, name=f"Partner {code}", is_customer=True)
    session.add(partner)
    session.flush()
    return partner


def _draft_quotation(
    session, company: Company, code: str
) -> Quotation:
    partner = _partner(session, f"CUST-{code}")
    quotation = Quotation(
        code=code,
        quotation_date=DAY,
        customer_id=partner.id,
        company_id=company.id,
        status=DocumentStatus.DRAFT,
    )
    session.add(quotation)
    session.flush()
    return quotation


def _intercompany(
    session,
    group: ReportingGroup,
    from_entity: Company,
    to_entity: Company,
    amount: str,
    doc_number: str,
) -> None:
    session.add(
        IntercompanyTransaction(
            group_id=group.id,
            from_entity_id=from_entity.id,
            to_entity_id=to_entity.id,
            transaction_date=DAY,
            doc_type="INVOICE",
            doc_number=doc_number,
            amount=Decimal(amount),
            currency="IDR",
            amount_in_group_ccy=Decimal(amount),
        )
    )
    session.flush()


def _closing_rows(session, scope_type: str, scope_id) -> int:
    session.flush()
    stmt = (
        select(func.count())
        .select_from(PeriodClosing)
        .where(
            PeriodClosing.scope_type == scope_type,
            PeriodClosing.scope_id == scope_id,
        )
    )
    return int(session.scalar(stmt) or 0)


# ----------------------------------------------------------------------
# Level 1 — entity closing
# ----------------------------------------------------------------------
def test_close_entity_period_records_a_closed_period(db_session) -> None:
    """A clean entity closes once; a second close returns the same row."""
    session, _factory = db_session
    alpha = _company(session, "PC-A")

    result = svc.close_entity_period(session, alpha.id, PERIOD, notes="Tutup Maret")

    assert result.status is ClosingStatus.CLOSED
    assert result.scope_type == svc.SCOPE_ENTITY
    assert result.scope_id == alpha.id
    assert result.period == PERIOD
    assert result.closed_at is not None
    assert result.notes == "Tutup Maret"
    assert svc.period_status(
        session, svc.SCOPE_ENTITY, alpha.id, PERIOD
    ) is ClosingStatus.CLOSED
    assert _closing_rows(session, svc.SCOPE_ENTITY, alpha.id) == 1

    again = svc.close_entity_period(session, alpha.id, PERIOD)
    assert again.id == result.id
    assert _closing_rows(session, svc.SCOPE_ENTITY, alpha.id) == 1


def test_a_draft_journal_blocks_the_entity_closing(db_session) -> None:
    """An unposted journal is still open; the closing must name it and write nothing."""
    session, _factory = db_session
    alpha = _company(session, "PC-DRAFT")
    cash = _account(session, alpha, "1100", AccountType.ASSET)
    equity = _account(session, alpha, "3100", AccountType.EQUITY)
    _journal(
        session,
        alpha,
        "PC-DRAFT-1",
        [(cash, "10", "0"), (equity, "0", "10")],
        status=DocumentStatus.DRAFT,
    )

    with pytest.raises(ValueError, match="transaksi OPEN") as raised:
        svc.close_entity_period(session, alpha.id, PERIOD)

    message = str(raised.value)
    assert "jurnal umum 1" in message
    assert "jurnal DRAFT" in message
    assert "dokumen DRAFT" not in message
    assert svc.period_status(
        session, svc.SCOPE_ENTITY, alpha.id, PERIOD
    ) is ClosingStatus.OPEN
    assert _closing_rows(session, svc.SCOPE_ENTITY, alpha.id) == 0


def test_a_draft_operational_document_blocks_the_entity_closing(db_session) -> None:
    """A draft quotation is not a transaction, but it still blocks the close."""
    session, _factory = db_session
    alpha = _company(session, "PC-DOC")
    _draft_quotation(session, alpha, "PC-QUO-1")

    with pytest.raises(ValueError, match="dokumen DRAFT") as raised:
        svc.close_entity_period(session, alpha.id, PERIOD)

    message = str(raised.value)
    assert "quotation 1" in message
    assert "transaksi OPEN" not in message
    assert svc.open_transactions(session, alpha.id, PERIOD) == ()
    assert svc.draft_documents(session, alpha.id, PERIOD) == (
        svc.PendingDocument("quotation", 1, svc.KIND_DOCUMENT),
    )
    assert _closing_rows(session, svc.SCOPE_ENTITY, alpha.id) == 0


def test_pending_validation_separates_transactions_from_documents(
    db_session,
) -> None:
    """One message part per kind; each helper only reports its own kind."""
    session, _factory = db_session
    alpha = _company(session, "PC-MIX")
    cash = _account(session, alpha, "1100", AccountType.ASSET)
    equity = _account(session, alpha, "3100", AccountType.EQUITY)
    _journal(
        session,
        alpha,
        "PC-MIX-JE",
        [(cash, "10", "0"), (equity, "0", "10")],
        status=DocumentStatus.DRAFT,
    )
    _draft_quotation(session, alpha, "PC-MIX-QUO")

    assert svc.open_transactions(session, alpha.id, PERIOD) == (
        svc.PendingDocument("jurnal umum", 1, svc.KIND_TRANSACTION),
    )
    assert svc.draft_documents(session, alpha.id, PERIOD) == (
        svc.PendingDocument("quotation", 1, svc.KIND_DOCUMENT),
    )
    assert set(svc.pending_documents(session, alpha.id, PERIOD)) == {
        svc.PendingDocument("jurnal umum", 1, svc.KIND_TRANSACTION),
        svc.PendingDocument("quotation", 1, svc.KIND_DOCUMENT),
    }

    with pytest.raises(ValueError, match="transaksi OPEN") as raised:
        svc.assert_entity_closable(
            session, alpha.id, PERIOD, entity_code=alpha.code
        )
    message = str(raised.value)
    assert "jurnal umum 1" in message
    assert "dokumen DRAFT" in message
    assert "quotation 1" in message
    assert _closing_rows(session, svc.SCOPE_ENTITY, alpha.id) == 0


def test_closed_period_accepts_only_adjustment_journals(db_session) -> None:
    """An ordinary posting is refused; an adjustment journal still passes."""
    session, _factory = db_session
    alpha = _company(session, "PC-ADJ")
    svc.close_entity_period(session, alpha.id, PERIOD)

    with pytest.raises(ValueError, match="hanya jurnal penyesuaian"):
        svc.assert_can_post(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)

    # The adjustment passes without raising.
    svc.assert_can_post(
        session, svc.SCOPE_ENTITY, alpha.id, PERIOD, is_adjustment=True
    )

    with pytest.raises(ValueError, match="tidak menerima posting biasa"):
        svc.assert_period_open(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)


def test_locked_period_is_immutable(db_session) -> None:
    """``LOCKED`` refuses ordinary postings, adjustments, and a second closing."""
    session, _factory = db_session
    alpha = _company(session, "PC-LOCK")
    svc.close_entity_period(session, alpha.id, PERIOD)

    locked = svc.lock_period(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)

    assert locked.status is ClosingStatus.LOCKED
    assert locked.is_locked is True
    for is_adjustment in (False, True):
        with pytest.raises(ValueError, match="LOCKED"):
            svc.assert_can_post(
                session,
                svc.SCOPE_ENTITY,
                alpha.id,
                PERIOD,
                is_adjustment=is_adjustment,
            )

    with pytest.raises(ValueError, match="LOCKED"):
        svc.close_entity_period(session, alpha.id, PERIOD)

    # A second lock call is a no-op.
    assert svc.lock_period(
        session, svc.SCOPE_ENTITY, alpha.id, PERIOD
    ).status is ClosingStatus.LOCKED


def test_locking_an_open_period_is_rejected(db_session) -> None:
    """Only a closed period can be locked."""
    session, _factory = db_session
    alpha = _company(session, "PC-OPEN")

    with pytest.raises(ValueError, match="belum ditutup"):
        svc.lock_period(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)


def test_unknown_entity_is_rejected(db_session) -> None:
    """Closing a missing entity names the problem instead of writing a row."""
    session, _factory = db_session
    with pytest.raises(ValueError, match="tidak ditemukan"):
        svc.close_entity_period(session, uuid4(), PERIOD)


# ----------------------------------------------------------------------
# Level 2 — group closing
# ----------------------------------------------------------------------
def _group_with_members(session):
    """A legal group: alpha is the root (100 %), beta is held at 80 %."""
    alpha = _company(session, "PCL-A")
    beta = _company(session, "PCL-B")
    group = _group(session, alpha)
    _membership(session, group, alpha)
    _membership(session, group, beta, alpha, "80")
    return group, alpha, beta


def test_group_closing_is_rejected_while_a_member_is_open(db_session) -> None:
    """No snapshot and no group row until every member is closed."""
    session, _factory = db_session
    group, alpha, beta = _group_with_members(session)
    svc.close_entity_period(session, alpha.id, PERIOD)

    with pytest.raises(ValueError, match="belum CLOSED") as raised:
        svc.close_group_period(session, group.id, PERIOD)

    message = str(raised.value)
    assert beta.code in message
    assert "OPEN" in message
    assert svc.period_status(
        session, svc.SCOPE_GROUP, group.id, PERIOD
    ) is ClosingStatus.OPEN
    assert _closing_rows(session, svc.SCOPE_GROUP, group.id) == 0
    assert svc.load_snapshots(session, group.id, PERIOD) == ()


def test_group_closable_validation_lists_every_open_member(db_session) -> None:
    """The gate is explicit: every member is reported with its status."""
    session, _factory = db_session
    group, alpha, beta = _group_with_members(session)

    with pytest.raises(ValueError, match="belum CLOSED") as raised:
        svc.assert_group_closable(session, group.id, PERIOD)

    message = str(raised.value)
    assert alpha.code in message
    assert beta.code in message
    assert "(OPEN)" in message

    svc.close_entity_period(session, alpha.id, PERIOD)
    svc.close_entity_period(session, beta.id, PERIOD)

    member_ids = svc.assert_group_closable(session, group.id, PERIOD)
    assert set(member_ids) == {alpha.id, beta.id}
    assert dict(
        svc.member_closing_statuses(session, group.id, PERIOD)
    ) == {
        alpha.id: ClosingStatus.CLOSED,
        beta.id: ClosingStatus.CLOSED,
    }


def test_locked_member_counts_as_closed_for_the_group(db_session) -> None:
    """``LOCKED`` is stricter than ``CLOSED``, so the group gate accepts it."""
    session, _factory = db_session
    group, alpha, beta = _group_with_members(session)
    svc.close_entity_period(session, alpha.id, PERIOD)
    svc.close_entity_period(session, beta.id, PERIOD)
    svc.lock_period(session, svc.SCOPE_ENTITY, beta.id, PERIOD)

    assert svc.assert_group_closable(session, group.id, PERIOD)
    assert dict(
        svc.member_closing_statuses(session, group.id, PERIOD)
    )[beta.id] is ClosingStatus.LOCKED



def test_group_closing_freezes_ownership_and_balances(db_session) -> None:
    """The snapshot is permanent, values are exact, and a re-run is a no-op."""
    session, _factory = db_session
    group, alpha, beta = _group_with_members(session)
    cash = _account(session, alpha, "1100", AccountType.ASSET)
    equity = _account(session, alpha, "3100", AccountType.EQUITY)
    _journal(
        session,
        alpha,
        "PCL-JE-1",
        [(cash, "1000", "0"), (equity, "0", "1000")],
    )
    svc.close_entity_period(session, alpha.id, PERIOD)
    svc.close_entity_period(session, beta.id, PERIOD)

    result = svc.close_group_period(session, group.id, PERIOD, notes="Grup Maret")

    assert result.closing.status is ClosingStatus.CLOSED
    assert result.closing.scope_type == svc.SCOPE_GROUP
    assert result.closing.scope_id == group.id
    assert result.closing.notes == "Grup Maret"
    assert result.member_count == 2
    assert result.consolidation is not None
    assert result.consolidation.is_reconciled is True

    snapshots = {snapshot.entity_id: snapshot for snapshot in result.snapshots}
    assert set(snapshots) == {alpha.id, beta.id}
    assert snapshots[alpha.id].effective_pct == Decimal("100.000")
    assert snapshots[beta.id].effective_pct == Decimal("80.000")
    assert snapshots[alpha.id].balances["1100"] == "1000.0000"
    assert snapshots[alpha.id].balances["3100"] == "1000.0000"
    assert (
        snapshots[alpha.id].balances[ts.TRANSLATION_RESERVE_ACCOUNT]
        == "0.0000"
    )
    assert all(
        isinstance(value, str)
        for value in snapshots[alpha.id].balances.values()
    )

    session.flush()
    stored = session.scalars(
        select(ConsolidationSnapshot).where(
            ConsolidationSnapshot.group_id == group.id,
            ConsolidationSnapshot.period == PERIOD,
        )
    ).all()
    assert len(stored) == 2
    assert svc.period_status(
        session, svc.SCOPE_GROUP, group.id, PERIOD
    ) is ClosingStatus.CLOSED

    # A second close returns the stored result instead of duplicating rows.
    again = svc.close_group_period(session, group.id, PERIOD)
    assert again.member_count == 2
    assert again.consolidation is None
    assert len(svc.load_snapshots(session, group.id, PERIOD)) == 2

    # Locked at group level means the closing can never be repeated.
    svc.lock_period(session, svc.SCOPE_GROUP, group.id, PERIOD)
    with pytest.raises(ValueError, match="LOCKED"):
        svc.close_group_period(session, group.id, PERIOD)


def test_unbalanced_intercompany_blocks_the_group_closing(db_session) -> None:
    """A reconciliation difference stops the closing before snapshots exist."""
    session, _factory = db_session
    group, alpha, beta = _group_with_members(session)
    _intercompany(session, group, alpha, beta, "1000", "PCL-IC-1")
    _intercompany(session, group, beta, alpha, "900", "PCL-IC-1")
    svc.close_entity_period(session, alpha.id, PERIOD)
    svc.close_entity_period(session, beta.id, PERIOD)

    with pytest.raises(ValueError, match="belum seimbang"):
        svc.close_group_period(session, group.id, PERIOD)

    assert svc.period_status(
        session, svc.SCOPE_GROUP, group.id, PERIOD
    ) is ClosingStatus.OPEN
    assert svc.load_snapshots(session, group.id, PERIOD) == ()


def test_restatement_targets_the_next_open_period(db_session) -> None:
    """A closed period is never reopened; the correction moves forward."""
    session, _factory = db_session
    alpha = _company(session, "PCL-R")

    with pytest.raises(ValueError, match="belum ditutup"):
        svc.restatement_target(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)

    svc.close_entity_period(session, alpha.id, PERIOD)

    assert (
        svc.restatement_target(session, svc.SCOPE_ENTITY, alpha.id, PERIOD)
        == NEXT_PERIOD
    )

    svc.close_entity_period(session, alpha.id, NEXT_PERIOD)
    assert svc.restatement_target(
        session, svc.SCOPE_ENTITY, alpha.id, NEXT_PERIOD
    ) == "2026-05"


