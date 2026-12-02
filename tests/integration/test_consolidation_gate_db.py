"""Integration tests for the consolidation gate and automatic elimination.

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* an intercompany difference **blocks** the consolidation before any translation
  query runs (the error is the reconciliation one, not a missing rate),
* a reconciled group is translated and its pairs are flagged as eliminated
  automatically, and a second run is a no-op,
* ``apply_eliminations=False`` previews the plan without touching a row,
* a tolerance absorbs a rounding difference,
* dividend pairs are reported separately from ordinary balances.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, DocumentStatus, GroupType
from model.company import Company
from model.group import GroupMembership, ReportingGroup
from model.intercompany import IntercompanyTransaction
from modules.consolidation import consolidation_service
from modules.intercompany import intercompany_service

PERIOD = "2026-03"
PERIOD_END = date(2026, 3, 31)
START = date(2026, 1, 1)
DAY = date(2026, 3, 10)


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
        code=f"CG-{parent.code}",
        name="Grup Konsolidasi",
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


def _group_with_members(session):
    alpha = _company(session, "CG-A")
    beta = _company(session, "CG-B")
    group = _group(session, alpha)
    _membership(session, group, alpha)
    _membership(session, group, beta, alpha, "80")
    return group, alpha, beta


def _intercompany(
    session,
    group: ReportingGroup,
    from_entity: Company,
    to_entity: Company,
    amount: str,
    doc_number: str,
    *,
    doc_type: str = "INVOICE",
    day: date = DAY,
) -> IntercompanyTransaction:
    row = IntercompanyTransaction(
        group_id=group.id,
        from_entity_id=from_entity.id,
        to_entity_id=to_entity.id,
        transaction_date=day,
        doc_type=doc_type,
        doc_number=doc_number,
        amount=Decimal(amount),
        currency="IDR",
        amount_in_group_ccy=Decimal(amount),
    )
    session.add(row)
    session.flush()
    return row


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


def _stored(factory) -> list[IntercompanyTransaction]:
    """Read the intercompany rows in a fresh session."""
    probe = factory()
    try:
        return list(probe.scalars(select(IntercompanyTransaction)).all())
    finally:
        probe.close()


# ----------------------------------------------------------------------
# The gate: a difference blocks consolidation
# ----------------------------------------------------------------------
def test_a_difference_blocks_consolidation_before_translation(
    db_session, session_scope_factory
) -> None:
    """The reconciliation gate wins over a later missing-rate failure."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)
    # This member needs a rate that does not exist. If translation ran before
    # the gate, the error would be "belum tersedia" instead.
    usd = _company(session, "CG-USD", "USD")
    _membership(session, group, usd, alpha)
    cash = _account(session, usd, "1100", AccountType.ASSET)
    _journal(session, usd, "CG-JE-USD", [(cash, "1000", "0")])

    _intercompany(session, group, alpha, beta, "1000", "IC-1")
    _intercompany(session, group, beta, alpha, "900", "IC-1")

    with pytest.raises(ValueError, match="belum seimbang") as raised:
        with session_scope_factory(factory) as work:
            consolidation_service.prepare_consolidation(work, group.id, PERIOD)
    assert "belum tersedia" not in str(raised.value)
    assert all(
        not row.is_eliminated
        for row in session.scalars(select(IntercompanyTransaction)).all()
    )

    with pytest.raises(ValueError, match="belum seimbang"):
        intercompany_service.validate_reconciliation(
            session, group.id, PERIOD_END
        )


# ----------------------------------------------------------------------
# Automatic elimination
# ----------------------------------------------------------------------
def test_reconciled_group_is_translated_and_eliminated(
    db_session, session_scope_factory
) -> None:
    """A balanced pair is flagged automatically inside the consolidation run."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)
    _intercompany(session, group, alpha, beta, "1000", "IC-2")
    _intercompany(session, group, beta, alpha, "1000", "IC-2")

    with session_scope_factory(factory) as work:
        result = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD
        )

    assert result.is_reconciled is True
    assert result.reporting_currency == "IDR"
    assert result.translation.member_count == 2
    assert result.has_eliminations is True
    assert result.eliminated_amount == Decimal("1000.0000")
    assert result.balance_amount == Decimal("1000.0000")
    assert result.dividend_amount == Decimal("0.0000")
    assert result.eliminated_transactions == 2

    rows = _stored(factory)
    assert len(rows) == 2
    assert all(row.is_eliminated for row in rows)
    assert all(row.eliminated_at is not None for row in rows)

    # A second run has nothing left to eliminate (idempotent).
    with session_scope_factory(factory) as work:
        again = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD
        )
    assert again.is_reconciled is True
    assert again.has_eliminations is False
    assert again.eliminated_transactions == 0
    assert again.translation.member_count == 2

    session.expire_all()
    report = intercompany_service.validate_reconciliation(
        session, group.id, PERIOD_END
    )
    assert report.is_reconciled is True
    assert report.lines == ()


def test_dry_run_builds_the_plan_without_flagging(
    db_session, session_scope_factory
) -> None:
    """A preview never writes the elimination flag."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)
    _intercompany(session, group, alpha, beta, "1000", "IC-3")
    _intercompany(session, group, beta, alpha, "1000", "IC-3")

    with session_scope_factory(factory) as work:
        preview = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD, apply_eliminations=False
        )

    assert preview.has_eliminations is True
    assert preview.eliminated_transactions == 0
    assert all(not row.is_eliminated for row in _stored(factory))

    with session_scope_factory(factory) as work:
        applied = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD
        )
    assert applied.eliminated_transactions == 2


def test_tolerance_absorbs_a_rounding_difference(
    db_session, session_scope_factory
) -> None:
    """A one-unit difference is accepted when the caller allows it."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)
    _intercompany(session, group, alpha, beta, "1000", "IC-4")
    _intercompany(session, group, beta, alpha, "999.5", "IC-4")

    with session_scope_factory(factory) as work:
        result = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD, tolerance=Decimal("1")
        )

    assert result.is_reconciled is True
    assert result.eliminated_amount == Decimal("999.5000")
    assert result.eliminated_transactions == 2


def test_dividend_pairs_are_reported_separately(
    db_session, session_scope_factory
) -> None:
    """A dividend pair is eliminated as a dividend, not as a balance."""
    session, factory = db_session
    group, alpha, beta = _group_with_members(session)
    _intercompany(
        session, group, alpha, beta, "500", "IC-5", doc_type="DIVIDEND"
    )
    _intercompany(
        session, group, beta, alpha, "500", "IC-5", doc_type="DIVIDEND"
    )

    with session_scope_factory(factory) as work:
        result = consolidation_service.prepare_consolidation(
            work, group.id, PERIOD
        )

    assert result.dividend_amount == Decimal("500.0000")
    assert result.balance_amount == Decimal("0.0000")
    assert result.eliminated_amount == Decimal("500.0000")
    assert result.elimination_plan.dividend_count == 1
    assert result.eliminated_transactions == 2


