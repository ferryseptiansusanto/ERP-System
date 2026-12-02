"""Integration tests for journal locking and restatement (``23-period-closing.md``).

The disposable database comes from ``tests/integration/conftest.py``. Each test
runs inside a transaction that is rolled back.

Covered here:

* an ``OPEN`` period accepts an ordinary journal,
* a ``CLOSED`` period refuses an ordinary journal but accepts an adjustment,
* a ``LOCKED`` period refuses an adjustment and refuses deleting a journal,
* a restatement is booked in the next open period, linked to the closed source,
* a restatement is refused when the source is open or the target is locked,
* closing/locking/restatement write an audit row.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from core.access_scope import AccessScope
from model.accounting import ChartOfAccounts, JournalEntry
from model.auth import AuditLog
from model.base import AccountType
from model.company import Branch, Company
from modules.consolidation import period_closing_service as svc

PERIOD = "2026-03"
NEXT_PERIOD = "2026-04"
DAY = "2026-03-15"
NEXT_DAY = "2026-04-10"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str = "JL-A") -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code="IDR")
    session.add(company)
    session.flush()
    return company


def _branch(session, company: Company) -> Branch:
    branch = Branch(company_id=company.id, code="JL-BR", name="Cabang Jurnal")
    session.add(branch)
    session.flush()
    return branch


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


def _close_period(session, company: Company, period: str) -> None:
    """Close and flush so the journal session on the same connection sees it."""
    svc.close_entity_period(session, company.id, period)
    session.flush()


def _lock_period(session, company: Company, period: str) -> None:
    svc.lock_period(session, svc.SCOPE_ENTITY, company.id, period)
    session.flush()


def _journals(session) -> list[JournalEntry]:
    session.expire_all()
    return list(session.scalars(select(JournalEntry)).all())


def _audit_actions(session, record_id: UUID) -> list[str]:
    session.expire_all()
    return list(
        session.scalars(
            select(AuditLog.action).where(AuditLog.record_id == record_id)
        ).all()
    )


def _setup(session):
    """Company + branch + two accounts used by every journal test."""
    company = _company(session)
    branch = _branch(session, company)
    cash = _account(session, company, "1100", AccountType.ASSET)
    equity = _account(session, company, "3100", AccountType.EQUITY)
    return company, branch, cash, equity


def _lines(cash, equity, amount: str = "100"):
    return [(cash.id, amount, "0"), (equity.id, "0", amount)]


# ----------------------------------------------------------------------
# OPEN period
# ----------------------------------------------------------------------
def test_open_period_accepts_an_ordinary_journal(patched_journal_logic) -> None:
    """Nothing blocks a normal posting while the period is OPEN."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)

    logic.create_entry("JL-1", DAY, "Jurnal biasa", _lines(cash, equity))

    assert logic.state.error_message == ""
    rows = _journals(session)
    assert len(rows) == 1
    entry = rows[0]
    assert entry.is_adjustment is False
    assert entry.source_period is None
    assert entry.entry_date.isoformat() == DAY
    assert "CREATE" in _audit_actions(session, entry.id)


# ----------------------------------------------------------------------
# CLOSED period
# ----------------------------------------------------------------------
def test_closed_period_rejects_an_ordinary_journal(
    patched_journal_logic,
) -> None:
    """``CLOSED`` only accepts an adjustment journal."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_entry("JL-2", DAY, "", _lines(cash, equity))

    assert "hanya jurnal penyesuaian" in logic.state.error_message
    assert _journals(session) == []


def test_closed_period_accepts_an_adjustment_journal(
    patched_journal_logic,
) -> None:
    """An adjustment is exactly what a closed period still allows."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_entry(
        "JL-ADJ-1",
        DAY,
        "Koreksi beban",
        _lines(cash, equity),
        is_adjustment=True,
    )

    assert logic.state.error_message == ""
    rows = _journals(session)
    assert len(rows) == 1
    assert rows[0].is_adjustment is True
    assert rows[0].source_period is None


# ----------------------------------------------------------------------
# LOCKED period
# ----------------------------------------------------------------------
def test_locked_period_refuses_every_change(patched_journal_logic) -> None:
    """``LOCKED`` refuses an adjustment, an ordinary journal, and a delete."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    logic.create_entry("JL-3", DAY, "", _lines(cash, equity))
    entry_id = _journals(session)[0].id
    _close_period(session, company, PERIOD)
    _lock_period(session, company, PERIOD)

    logic.create_entry(
        "JL-ADJ-2",
        DAY,
        "",
        _lines(cash, equity),
        is_adjustment=True,
    )
    assert "LOCKED" in logic.state.error_message

    logic.create_entry("JL-4", DAY, "", _lines(cash, equity))
    assert "LOCKED" in logic.state.error_message

    logic.delete_entry(entry_id)
    assert "LOCKED" in logic.state.error_message

    rows = _journals(session)
    assert len(rows) == 1
    assert rows[0].code == "JL-3"


# ----------------------------------------------------------------------
# Restatement
# ----------------------------------------------------------------------
def test_restatement_is_booked_in_the_next_open_period(
    patched_journal_logic,
) -> None:
    """``create_restatement`` links the next period back to the closed one."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_restatement(
        "JL-R-1", PERIOD, "Koreksi material", _lines(cash, equity)
    )

    assert logic.state.error_message == ""
    rows = _journals(session)
    assert len(rows) == 1
    entry = rows[0]
    assert entry.entry_date == date(2026, 4, 1)
    assert entry.is_adjustment is True
    assert entry.source_period == PERIOD
    assert "RESTATEMENT" in _audit_actions(session, entry.id)


def test_restatement_requires_a_closed_source(patched_journal_logic) -> None:
    """An open source period is not restated; it is simply still open."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)

    logic.create_restatement("JL-R-2", PERIOD, "", _lines(cash, equity))

    assert "belum ditutup" in logic.state.error_message
    assert _journals(session) == []


def test_restatement_requires_an_open_target(patched_journal_logic) -> None:
    """The correction cannot be booked into an already locked next period."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)
    _close_period(session, company, NEXT_PERIOD)
    _lock_period(session, company, NEXT_PERIOD)

    logic.create_restatement("JL-R-3", PERIOD, "", _lines(cash, equity))

    assert "harus OPEN" in logic.state.error_message
    assert _journals(session) == []


def test_restatement_rejects_a_date_outside_the_target(
    patched_journal_logic,
) -> None:
    """A restatement dated in the source period is refused."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_restatement(
        "JL-R-4", PERIOD, "", _lines(cash, equity), entry_date=DAY
    )

    assert "harus dibukukan pada periode 2026-04" in logic.state.error_message
    assert _journals(session) == []


def test_create_entry_with_source_period_is_a_restatement(
    patched_journal_logic,
) -> None:
    """The lower-level ``create_entry`` accepts the same restatement link."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_entry(
        "JL-R-5",
        NEXT_DAY,
        "",
        _lines(cash, equity),
        is_adjustment=True,
        source_period=PERIOD,
    )

    assert logic.state.error_message == ""
    entry = _journals(session)[0]
    assert entry.source_period == PERIOD
    assert entry.is_adjustment is True


def test_source_period_requires_an_adjustment(
    patched_journal_logic,
) -> None:
    """An ordinary journal cannot claim to correct a closed period."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    _close_period(session, company, PERIOD)

    logic.create_entry(
        "JL-R-6",
        NEXT_DAY,
        "",
        _lines(cash, equity),
        source_period=PERIOD,
    )

    assert "harus berupa jurnal penyesuaian" in logic.state.error_message
    assert _journals(session) == []


# ----------------------------------------------------------------------
# Delete + audit
# ----------------------------------------------------------------------
def test_delete_in_an_open_period_is_allowed(patched_journal_logic) -> None:
    """A posted journal may still be corrected while the period is open."""
    logic, session, _factory = patched_journal_logic
    company, branch, cash, equity = _setup(session)
    logic.scope = AccessScope.for_branch(company.id, branch.id)
    logic.create_entry("JL-5", DAY, "", _lines(cash, equity))
    entry_id = _journals(session)[0].id

    logic.delete_entry(entry_id)

    assert logic.state.error_message == ""
    assert _journals(session) == []
    assert "DELETE" in _audit_actions(session, entry_id)


def test_closing_and_locking_are_audited(patched_journal_logic) -> None:
    """Closing and locking leave an audit row keyed by the closing id."""
    _logic, session, _factory = patched_journal_logic
    company, _branch_row, _cash, _equity = _setup(session)
    _close_period(session, company, PERIOD)
    closing = svc.get_closing(
        session, svc.SCOPE_ENTITY, company.id, PERIOD
    )
    assert closing is not None
    _lock_period(session, company, PERIOD)

    assert set(_audit_actions(session, closing.id)) == {"CLOSE", "LOCK"}



