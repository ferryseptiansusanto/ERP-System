"""Integration tests for the intercompany reconciliation module.

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* the logic layer records both legs through ``get_db_session`` and reads back
  what it wrote,
* the amount is translated into the group currency with the rate of the
  transaction date,
* a balanced pair is eliminated and can be reopened,
* an unbalanced pair blocks the elimination before a single row is flagged,
* both entities must be members of the group,
* the group (consolidation) mode is read-only,
* PostgreSQL enforces the self-pair guard.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core.access_scope import AccessScope
from model.base import GroupType, TranslationType
from model.company import Company
from model.consolidation import ExchangeRate
from model.group import GroupMembership, ReportingGroup
from model.intercompany import IntercompanyTransaction

START = date(2026, 1, 1)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str, currency: str = "IDR") -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code=currency)
    session.add(company)
    session.flush()
    return company


def _group_with_members(session, *, beta_currency: str = "IDR"):
    """Group of A (holding), B (80 %), C (60 %); D stays outside."""
    alpha = _company(session, "IC-A")
    beta = _company(session, "IC-B", beta_currency)
    gamma = _company(session, "IC-C")
    delta = _company(session, "IC-D")
    group = ReportingGroup(
        code="IC-GRP",
        name="Grup Intercompany",
        group_type=GroupType.LEGAL,
        parent_entity_id=alpha.id,
        reporting_currency="IDR",
    )
    session.add(group)
    session.flush()
    session.add_all(
        [
            GroupMembership(
                group_id=group.id,
                entity_id=alpha.id,
                parent_entity_id=None,
                ownership_pct=Decimal("100"),
                effective_from=START,
            ),
            GroupMembership(
                group_id=group.id,
                entity_id=beta.id,
                parent_entity_id=alpha.id,
                ownership_pct=Decimal("80"),
                effective_from=START,
            ),
            GroupMembership(
                group_id=group.id,
                entity_id=gamma.id,
                parent_entity_id=alpha.id,
                ownership_pct=Decimal("60"),
                effective_from=START,
            ),
        ]
    )
    session.flush()
    return group, alpha, beta, gamma, delta


def _stored(factory) -> list[IntercompanyTransaction]:
    """Read the transaction rows in a fresh session (no stale identity map)."""
    probe = factory()
    try:
        return list(probe.scalars(select(IntercompanyTransaction)).all())
    finally:
        probe.close()


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------
def test_reconciled_pair_is_eliminated_and_can_be_reopened(
    patched_intercompany_logic,
) -> None:
    """Both legs are recorded, eliminated, and one can be reopened."""
    logic, session, factory = patched_intercompany_logic
    group, alpha, beta, _gamma, _delta = _group_with_members(session)

    logic.refresh()
    assert logic.state.error_message == "", logic.state.error_message
    assert logic.state.selected_group_id == group.id
    assert logic.state.reporting_currency == "IDR"

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "INV-1", "1000", "IDR"
    )
    assert logic.state.error_message == "", logic.state.error_message
    logic.record_transaction(
        beta.id, alpha.id, "2026-03-10", "INVOICE", "INV-1", "1000", "IDR"
    )
    assert logic.state.error_message == "", logic.state.error_message

    # Two open rows, one balanced pair.
    assert logic.state.open_count == 2
    assert logic.state.is_reconciled is True
    assert logic.state.difference_total == Decimal("0.0000")
    assert len(logic.state.reconciliations) == 1

    logic.eliminate()
    assert logic.state.error_message == "", logic.state.error_message
    assert logic.state.eliminated_rows == 2

    rows = _stored(factory)
    assert len(rows) == 2
    assert all(row.is_eliminated for row in rows)
    assert all(row.eliminated_at is not None for row in rows)

    # Nothing is left to reconcile or eliminate.
    logic.reconcile()
    assert "Belum ada transaksi" in logic.state.success_message
    logic.eliminate()
    assert "Tidak ada transaksi" in logic.state.error_message

    # Reopening one leg makes the pair unbalanced again.
    logic.reopen_transaction(rows[0].id)
    assert logic.state.error_message == "", logic.state.error_message
    state = {row.id: row for row in _stored(factory)}
    assert state[rows[0].id].is_eliminated is False
    assert state[rows[0].id].eliminated_at is None
    assert logic.state.is_reconciled is False


def test_recording_translates_into_the_group_currency(
    patched_intercompany_logic,
) -> None:
    """A USD invoice stores its IDR value at the transaction-date rate."""
    logic, session, factory = patched_intercompany_logic
    group, alpha, beta, _gamma, _delta = _group_with_members(
        session, beta_currency="USD"
    )
    session.add(
        ExchangeRate(
            from_currency="USD",
            to_currency="IDR",
            rate=Decimal("15500"),
            rate_date=date(2026, 3, 10),
            rate_type=TranslationType.CLOSING,
        )
    )
    session.flush()

    logic.refresh()
    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "USD-1", "100", "USD"
    )
    assert logic.state.error_message == "", logic.state.error_message
    logic.record_transaction(
        beta.id, alpha.id, "2026-03-10", "INVOICE", "USD-1", "1550000", "IDR"
    )
    assert logic.state.error_message == "", logic.state.error_message

    rows = _stored(factory)
    usd_row = next(row for row in rows if row.currency == "USD")
    assert usd_row.amount == Decimal("100.0000")
    assert usd_row.amount_in_group_ccy == Decimal("1550000.0000")
    assert logic.state.is_reconciled is True


# ----------------------------------------------------------------------
# The blocking difference
# ----------------------------------------------------------------------
def test_a_difference_blocks_the_elimination(patched_intercompany_logic) -> None:
    """No row is flagged while the pair still differs."""
    logic, session, factory = patched_intercompany_logic
    _group, alpha, beta, _gamma, _delta = _group_with_members(session)
    logic.refresh()

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "INV-2", "1000", "IDR"
    )
    assert logic.state.error_message == "", logic.state.error_message
    logic.record_transaction(
        beta.id, alpha.id, "2026-03-10", "INVOICE", "INV-2", "900", "IDR"
    )
    assert logic.state.error_message == "", logic.state.error_message

    assert logic.state.is_reconciled is False
    assert logic.state.difference_total == Decimal("100.0000")

    logic.reconcile()
    assert "belum seimbang" in logic.state.error_message
    assert "Konsolidasi diblokir" in logic.state.error_message

    logic.eliminate()
    assert "belum seimbang" in logic.state.error_message
    assert logic.state.eliminated_rows == 0
    assert all(not row.is_eliminated for row in _stored(factory))


# ----------------------------------------------------------------------
# Negative cases: the transaction is validated before it is written
# ----------------------------------------------------------------------
def test_invalid_transactions_are_rejected(patched_intercompany_logic) -> None:
    """Every guard produces a user-facing message and no row."""
    logic, session, factory = patched_intercompany_logic
    _group, alpha, beta, _gamma, delta = _group_with_members(session)
    logic.refresh()

    logic.record_transaction(
        alpha.id, alpha.id, "2026-03-10", "INVOICE", "X-1", "100", "IDR"
    )
    assert "tidak boleh sama" in logic.state.error_message

    logic.record_transaction(
        alpha.id, delta.id, "2026-03-10", "INVOICE", "X-2", "100", "IDR"
    )
    assert "bukan anggota" in logic.state.error_message

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "X-3", "0", "IDR"
    )
    assert "lebih dari 0" in logic.state.error_message

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "SURAT", "X-4", "100", "IDR"
    )
    assert "tidak dikenal" in logic.state.error_message

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "", "100", "IDR"
    )
    assert "Nomor dokumen" in logic.state.error_message

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "X-5", "100", "US"
    )
    assert "3 huruf" in logic.state.error_message

    # A USD transaction without a rate must not be stored with a guessed value.
    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "X-6", "100", "USD"
    )
    assert "belum tersedia" in logic.state.error_message

    # Bad input text is reported through the state, not raised at the UI.
    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "X-7", "abc", "IDR"
    )
    assert "angka yang valid" in logic.state.error_message
    logic.record_transaction(
        alpha.id, beta.id, "10-03-2026", "INVOICE", "X-8", "100", "IDR"
    )
    assert "YYYY-MM-DD" in logic.state.error_message

    assert _stored(factory) == []


def test_group_mode_is_read_only(
    db_session, monkeypatch, session_scope_factory
) -> None:
    """The consolidation view across every company cannot write."""
    from modules.intercompany import intercompany_logic
    from modules.intercompany.intercompany_logic import IntercompanyLogic
    from modules.intercompany.intercompany_state import IntercompanyState

    session, factory = db_session
    monkeypatch.setattr(
        intercompany_logic,
        "get_db_session",
        lambda: session_scope_factory(factory),
    )
    logic = IntercompanyLogic(
        state=IntercompanyState(),
        on_change=lambda: None,
        scope=AccessScope.for_all_companies(),
    )
    _group, alpha, beta, _gamma, _delta = _group_with_members(session)
    logic.refresh()

    logic.record_transaction(
        alpha.id, beta.id, "2026-03-10", "INVOICE", "IC-RO", "100", "IDR"
    )
    assert "Mode grup" in logic.state.error_message
    assert _stored(factory) == []


# ----------------------------------------------------------------------
# PostgreSQL guard
# ----------------------------------------------------------------------
def test_database_rejects_a_transaction_from_an_entity_to_itself(
    db_session,
) -> None:
    """The self-pair check is enforced by the database, not only by the logic."""
    session, _factory = db_session
    group, alpha, _beta, _gamma, _delta = _group_with_members(session)
    session.add(
        IntercompanyTransaction(
            group_id=group.id,
            from_entity_id=alpha.id,
            to_entity_id=alpha.id,
            transaction_date=date(2026, 3, 10),
            doc_type="INVOICE",
            doc_number="SELF-1",
            amount=Decimal("100"),
            currency="IDR",
            amount_in_group_ccy=Decimal("100"),
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


