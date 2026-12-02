"""Pure tests for the period-closing status rules (``23-period-closing.md``).

No database connection: the status guard and the snapshot serialisation are
pure functions, so they run in CI without PostgreSQL. The full two-level flow is
covered by ``tests/integration/test_period_closing_db.py``.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from model.base import AccountType, ClosingStatus, DocumentStatus
from modules.consolidation import period_closing_service as svc
from modules.consolidation import translation_service as ts


# ----------------------------------------------------------------------
# Scope and period helpers
# ----------------------------------------------------------------------
def test_scope_type_is_normalised() -> None:
    """Lower case and surrounding spaces are accepted."""
    assert svc.normalize_scope_type(" entity ") == svc.SCOPE_ENTITY
    assert svc.normalize_scope_type("group") == svc.SCOPE_GROUP
    assert svc.SCOPE_TYPES == ("ENTITY", "GROUP")


def test_unknown_scope_type_is_rejected() -> None:
    """A closing is only ever per entity or per group."""
    with pytest.raises(ValueError, match="ENTITY atau GROUP"):
        svc.normalize_scope_type("BRANCH")


@pytest.mark.parametrize("period", ["2026-01", "2026-12", " 2026-03 "])
def test_valid_period_is_returned(period: str) -> None:
    """``YYYY-MM`` is the only accepted period shape."""
    assert svc.validate_period(period) == period.strip()


@pytest.mark.parametrize("period", ["2026-3", "2026-13", "2026-00", "", "Maret"])
def test_invalid_period_is_rejected(period: str) -> None:
    """A malformed period cannot become a closing key."""
    with pytest.raises(ValueError, match="YYYY-MM"):
        svc.validate_period(period)


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("2026-03", "2026-04"),
        ("2026-11", "2026-12"),
        ("2026-12", "2027-01"),
        ("2027-01", "2027-02"),
    ],
)
def test_next_period_rolls_over_the_year(period: str, expected: str) -> None:
    """Restatement always targets the following month."""
    assert svc.next_period(period) == expected


# ----------------------------------------------------------------------
# The status contract
# ----------------------------------------------------------------------
def test_open_period_accepts_every_posting() -> None:
    """There is nothing to block while the period is open."""
    svc.check_posting_allowed(ClosingStatus.OPEN)
    svc.check_posting_allowed(ClosingStatus.OPEN, is_adjustment=True)


def test_closed_period_refuses_an_ordinary_posting() -> None:
    """``CLOSED`` only accepts an adjustment journal."""
    with pytest.raises(ValueError, match="hanya jurnal penyesuaian"):
        svc.check_posting_allowed(ClosingStatus.CLOSED, period="2026-03")


def test_closed_period_accepts_an_adjustment_journal() -> None:
    """A closing correction is precisely what ``CLOSED`` still allows."""
    svc.check_posting_allowed(
        ClosingStatus.CLOSED, is_adjustment=True, period="2026-03"
    )


@pytest.mark.parametrize("is_adjustment", [False, True])
def test_locked_period_refuses_every_posting(is_adjustment: bool) -> None:
    """``LOCKED`` is immutable, even for an adjustment journal."""
    with pytest.raises(ValueError, match="LOCKED"):
        svc.check_posting_allowed(
            ClosingStatus.LOCKED,
            is_adjustment=is_adjustment,
            period="2026-03",
        )


def test_closable_rules() -> None:
    """An open or closed period may be closed; a locked one may not."""
    svc.check_closable(ClosingStatus.OPEN)
    svc.check_closable(ClosingStatus.CLOSED)
    with pytest.raises(ValueError, match="tidak dapat ditutup ulang"):
        svc.check_closable(ClosingStatus.LOCKED, period="2026-03")


def test_posting_blocked_constant_matches_the_rules() -> None:
    """The exported constant is what the guard implements."""
    assert svc.POSTING_BLOCKED == {
        ClosingStatus.CLOSED,
        ClosingStatus.LOCKED,
    }


def test_open_transaction_and_draft_document_are_distinguished() -> None:
    """A pending journal is an OPEN transaction; an operational row is a DRAFT."""
    assert svc.OPEN_TRANSACTION_STATUSES == {DocumentStatus.DRAFT}
    assert svc.DRAFT_DOCUMENT_STATUSES == {DocumentStatus.DRAFT}
    assert svc.KIND_TRANSACTION == "TRANSAKSI"
    assert svc.KIND_DOCUMENT == "DOKUMEN"

    transaction = svc.PendingDocument(
        "jurnal umum", 2, svc.KIND_TRANSACTION
    )
    document = svc.PendingDocument("quotation", 1)
    assert transaction.is_transaction is True
    assert document.is_transaction is False


# ----------------------------------------------------------------------
# Snapshot serialisation
# ----------------------------------------------------------------------
def _translated() -> ts.TranslationResult:
    """Assets 1 000, liabilities 400, equity 500 (USD -> IDR at 2/1.8/1.5)."""
    rates = ts.RateSet(
        closing=Decimal("2"),
        average=Decimal("1.8"),
        historical=Decimal("1.5"),
    )
    balances = [
        ts.AccountBalance("1100", "Kas", AccountType.ASSET, Decimal("1000")),
        ts.AccountBalance("2100", "Utang", AccountType.LIABILITY, Decimal("400")),
        ts.AccountBalance("3100", "Modal", AccountType.EQUITY, Decimal("500")),
        ts.AccountBalance("4100", "Pendapatan", AccountType.REVENUE, Decimal("200")),
        ts.AccountBalance("5100", "Beban", AccountType.EXPENSE, Decimal("100")),
    ]
    return ts.translate_account_balances(
        balances,
        rates,
        entity_currency="USD",
        reporting_currency="IDR",
        period="2026-03",
    )


def test_snapshot_balances_are_decimal_strings() -> None:
    """The JSON payload never contains a ``float``."""
    balances = svc.snapshot_balances(_translated())

    assert balances["1100"] == "2000.0000"
    assert balances["2100"] == "800.0000"
    assert balances["3100"] == "750.0000"
    assert balances["4100"] == "360.0000"
    assert balances["5100"] == "180.0000"
    assert balances[ts.TRANSLATION_RESERVE_ACCOUNT] == "450.0000"
    assert all(isinstance(value, str) for value in balances.values())


def test_snapshot_balances_include_the_translation_reserve() -> None:
    """The reserve is part of the frozen balance sheet, not a forgotten line."""
    balances = svc.snapshot_balances(_translated())
    assert ts.TRANSLATION_RESERVE_ACCOUNT in balances
