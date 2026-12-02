"""Unit tests for the intercompany reconciliation engine (``22-intercompany.md``).

Pure tests: no database connection. The engine receives
:class:`~modules.intercompany.intercompany_service.IntercompanyEntry` snapshots
and returns a reconciliation report or an elimination plan, so the matching
rules, the blocking difference, and the automatic plan can be verified without
PostgreSQL.

Covered here:

* both legs of a pair are compared and a difference blocks consolidation,
* a tolerance absorbs a small rounding difference,
* eliminated rows, other groups, and future dates are ignored,
* the elimination plan is only produced for a reconciled report,
* dividends are distinguished from ordinary balances,
* the ORM-to-snapshot adapter keeps every ``Decimal`` intact.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from model.intercompany import IntercompanyTransaction
from modules.intercompany import intercompany_service as svc

GROUP = UUID(int=100)
OTHER_GROUP = UUID(int=200)
A, B, C = UUID(int=1), UUID(int=2), UUID(int=3)
DAY = date(2026, 3, 10)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _entry(
    number: int,
    from_entity: UUID,
    to_entity: UUID,
    amount: str,
    *,
    group: UUID = GROUP,
    day: date = DAY,
    doc_type: str = "INVOICE",
    eliminated: bool = False,
) -> svc.IntercompanyEntry:
    return svc.IntercompanyEntry(
        id=UUID(int=number),
        group_id=group,
        from_entity_id=from_entity,
        to_entity_id=to_entity,
        transaction_date=day,
        doc_type=doc_type,
        doc_number=f"DOC-{number}",
        amount=Decimal(amount),
        currency="IDR",
        amount_in_group_ccy=Decimal(amount),
        is_eliminated=eliminated,
    )


def _report(entries, *, as_of=DAY, tolerance=svc.ZERO):
    return svc.build_reconciliation(
        GROUP, entries, as_of_date=as_of, tolerance=tolerance
    )


# ----------------------------------------------------------------------
# Reconciliation: happy path
# ----------------------------------------------------------------------
def test_pair_key_is_stable_and_symmetric() -> None:
    """The pair order never depends on which side recorded first."""
    assert svc.pair_key(B, A) == (A, B)
    assert svc.pair_key(A, B) == (A, B)


def test_balanced_pair_is_reconciled() -> None:
    """A receivable of 1 000 matches the payable of 1 000."""
    report = _report(
        [
            _entry(1, A, B, "1000"),
            _entry(2, B, A, "1000"),
        ]
    )
    assert len(report.lines) == 1
    line = report.lines[0]
    assert (line.first_entity_id, line.second_entity_id) == (A, B)
    assert line.first_to_second == Decimal("1000.0000")
    assert line.second_to_first == Decimal("1000.0000")
    assert line.difference == svc.ZERO
    assert line.balanced_amount == Decimal("1000.0000")
    assert line.is_reconciled is True
    assert report.is_reconciled is True
    assert report.transaction_count == 2
    assert report.difference_total == svc.ZERO
    report.assert_reconciled()  # does not raise


def test_legs_are_summed_per_pair() -> None:
    """Several transactions between the same pair are compared in total."""
    report = _report(
        [
            _entry(1, A, B, "600"),
            _entry(2, A, B, "400"),
            _entry(3, B, A, "700"),
            _entry(4, B, A, "300"),
        ]
    )
    assert report.lines[0].first_to_second == Decimal("1000.0000")
    assert report.lines[0].second_to_first == Decimal("1000.0000")
    assert report.lines[0].transaction_count == 4


def test_two_pairs_produce_two_lines_in_stable_order() -> None:
    """The report is sorted by entity id, so rendering never jumps around."""
    report = _report(
        [
            _entry(1, B, C, "500"),
            _entry(2, C, B, "500"),
            _entry(3, A, B, "100"),
            _entry(4, B, A, "100"),
        ]
    )
    assert [
        (line.first_entity_id, line.second_entity_id) for line in report.lines
    ] == [(A, B), (B, C)]
    assert report.is_reconciled is True


# ----------------------------------------------------------------------
# Reconciliation: the difference blocks consolidation
# ----------------------------------------------------------------------
def test_a_difference_is_reported_and_blocks_consolidation() -> None:
    """1 000 receivable against 900 payable leaves a 100 difference."""
    report = _report(
        [
            _entry(1, A, B, "1000"),
            _entry(2, B, A, "900"),
        ]
    )
    line = report.lines[0]
    assert line.difference == Decimal("100.0000")
    assert line.is_reconciled is False
    assert report.is_reconciled is False
    assert report.difference_total == Decimal("100.0000")
    assert report.unbalanced_lines == (line,)

    with pytest.raises(ValueError, match="belum seimbang") as raised:
        report.assert_reconciled({A: "PT Alpha", B: "PT Beta"})
    message = str(raised.value)
    assert "PT Alpha" in message and "PT Beta" in message
    assert "Konsolidasi diblokir" in message


def test_tolerance_absorbs_a_rounding_difference() -> None:
    """A one-unit difference is accepted when the user allows it."""
    report = _report(
        [
            _entry(1, A, B, "1000.5"),
            _entry(2, B, A, "1000"),
        ],
        tolerance=Decimal("1"),
    )
    line = report.lines[0]
    assert line.difference == Decimal("0.5000")
    assert line.is_reconciled is True
    assert line.balanced_amount == Decimal("1000.0000")
    report.assert_reconciled()


def test_a_negative_tolerance_is_rejected() -> None:
    """A tolerance below zero would invert the comparison."""
    with pytest.raises(ValueError, match="negatif"):
        _report([], tolerance=Decimal("-1"))


def test_one_unbalanced_pair_blocks_the_whole_report() -> None:
    """A balanced pair never hides an unbalanced one."""
    report = _report(
        [
            _entry(1, A, B, "100"),
            _entry(2, B, A, "100"),
            _entry(3, B, C, "700"),
            _entry(4, C, B, "600"),
        ]
    )
    assert report.is_reconciled is False
    with pytest.raises(ValueError, match="belum seimbang"):
        report.assert_reconciled()


# ----------------------------------------------------------------------
# Reconciliation: what must be ignored
# ----------------------------------------------------------------------
def test_eliminated_transactions_are_ignored() -> None:
    """A second elimination run finds nothing to do."""
    report = _report(
        [
            _entry(1, A, B, "1000", eliminated=True),
            _entry(2, B, A, "1000", eliminated=True),
        ]
    )
    assert report.lines == ()
    assert report.is_reconciled is True
    assert report.transaction_count == 0


def test_entries_of_another_group_are_ignored() -> None:
    """A transaction belongs to exactly one group."""
    report = _report(
        [
            _entry(1, A, B, "1000"),
            _entry(2, B, A, "1000", group=OTHER_GROUP),
        ]
    )
    assert report.lines[0].second_to_first == svc.ZERO
    assert report.is_reconciled is False


def test_entries_after_the_cut_off_date_are_ignored() -> None:
    """An end-of-month reconciliation never includes next month."""
    report = _report(
        [
            _entry(1, A, B, "1000"),
            _entry(2, B, A, "1000", day=date(2026, 4, 1)),
        ]
    )
    assert report.transaction_count == 1
    assert report.lines[0].second_to_first == svc.ZERO


def test_an_empty_group_is_reconciled_by_definition() -> None:
    """No transactions means nothing to block."""
    report = _report([])
    assert report.lines == ()
    assert report.is_reconciled is True
    assert report.difference_total == svc.ZERO
    report.assert_reconciled()


# ----------------------------------------------------------------------
# Elimination plan
# ----------------------------------------------------------------------
def test_plan_eliminates_each_reconciled_pair_once() -> None:
    """Both legs collapse into one pair-level elimination."""
    entries = [_entry(1, A, B, "1000"), _entry(2, B, A, "1000")]
    plan = svc.build_elimination_plan(_report(entries), entries)

    assert plan.is_empty is False
    assert len(plan.entries) == 1
    entry = plan.entries[0]
    assert (entry.first_entity_id, entry.second_entity_id) == (A, B)
    assert entry.kind == svc.KIND_BALANCE
    assert entry.amount == Decimal("1000.0000")
    assert entry.doc_types == ("INVOICE",)
    assert entry.transaction_ids == tuple(
        sorted((UUID(int=1), UUID(int=2)), key=str)
    )
    assert plan.total_amount == Decimal("1000.0000")


def test_plan_refuses_an_unbalanced_report() -> None:
    """Partial elimination would misstate the consolidated statements."""
    entries = [_entry(1, A, B, "1000"), _entry(2, B, A, "900")]
    with pytest.raises(ValueError, match="belum seimbang"):
        svc.build_elimination_plan(_report(entries), entries)


def test_plan_flags_a_dividend_pair() -> None:
    """A dividend is eliminated separately from an ordinary balance."""
    entries = [
        _entry(1, A, B, "500", doc_type="DIVIDEND"),
        _entry(2, B, A, "500", doc_type="DIVIDEND"),
    ]
    plan = svc.build_elimination_plan(_report(entries), entries)
    assert plan.entries[0].kind == svc.KIND_DIVIDEND
    assert plan.entries[0].doc_types == ("DIVIDEND",)


def test_mixed_document_types_are_a_balance_elimination() -> None:
    """Only a pure dividend pair is treated as a dividend elimination."""
    entries = [
        _entry(1, A, B, "700", doc_type="INVOICE"),
        _entry(2, A, B, "300", doc_type="LOAN"),
        _entry(3, B, A, "1000", doc_type="JOURNAL"),
    ]
    plan = svc.build_elimination_plan(_report(entries), entries)
    assert plan.entries[0].kind == svc.KIND_BALANCE
    assert plan.entries[0].doc_types == ("INVOICE", "JOURNAL", "LOAN")


def test_plan_is_empty_without_transactions() -> None:
    """Nothing to eliminate is a valid, empty plan."""
    plan = svc.build_elimination_plan(_report([]), [])
    assert plan.is_empty is True
    assert plan.total_amount == svc.ZERO
    assert plan.balance_amount == svc.ZERO
    assert plan.dividend_amount == svc.ZERO
    assert plan.balance_count == 0
    assert plan.dividend_count == 0
    assert plan.transaction_ids == ()


def test_plan_reports_totals_per_kind() -> None:
    """Ordinary balances and dividends are totalled separately."""
    entries = [
        _entry(1, A, B, "1000", doc_type="INVOICE"),
        _entry(2, B, A, "1000", doc_type="INVOICE"),
        _entry(3, A, C, "500", doc_type="DIVIDEND"),
        _entry(4, C, A, "500", doc_type="DIVIDEND"),
    ]
    plan = svc.build_elimination_plan(_report(entries), entries)

    assert plan.balance_count == 1
    assert plan.dividend_count == 1
    assert plan.balance_amount == Decimal("1000.0000")
    assert plan.dividend_amount == Decimal("500.0000")
    assert plan.total_amount == Decimal("1500.0000")


def test_plan_uses_the_smaller_leg_when_a_tolerance_applies() -> None:
    """Eliminating never removes more than both entities recorded."""
    entries = [
        _entry(1, A, B, "1000.5"),
        _entry(2, B, A, "1000"),
    ]
    plan = svc.build_elimination_plan(
        _report(entries, tolerance=Decimal("1")), entries
    )
    assert plan.entries[0].amount == Decimal("1000.0000")


def test_plan_ignores_already_eliminated_rows() -> None:
    """A row flagged by a previous run is not part of a new plan."""
    entries = [_entry(1, A, B, "1000"), _entry(2, B, A, "1000")]
    report = _report(entries)
    later = entries + [_entry(3, A, B, "50", eliminated=True)]
    plan = svc.build_elimination_plan(report, later)
    assert UUID(int=3) not in plan.transaction_ids
    assert len(plan.transaction_ids) == 2


def test_plan_respects_the_cut_off_date() -> None:
    """An April mirror is not part of a March elimination."""
    entries = [
        _entry(1, A, B, "1000"),
        _entry(2, B, A, "1000", day=date(2026, 4, 1)),
    ]
    report = _report(entries, as_of=DAY)
    with pytest.raises(ValueError, match="belum seimbang"):
        svc.build_elimination_plan(report, entries)


# ----------------------------------------------------------------------
# ORM adapter
# ----------------------------------------------------------------------
def test_entry_from_row_keeps_every_decimal_intact() -> None:
    """The snapshot never converts money to ``float``."""
    row = IntercompanyTransaction(
        id=UUID(int=7),
        group_id=GROUP,
        from_entity_id=A,
        to_entity_id=B,
        transaction_date=DAY,
        doc_type="INVOICE",
        doc_number="INV-7",
        amount=Decimal("1250.5000"),
        currency="USD",
        amount_in_group_ccy=Decimal("19382750.0000"),
        is_eliminated=False,
        eliminated_at=None,
    )
    snapshot = svc.entry_from_row(row)
    assert isinstance(snapshot, svc.IntercompanyEntry)
    assert snapshot.amount == Decimal("1250.5000")
    assert snapshot.amount_in_group_ccy == Decimal("19382750.0000")
    assert snapshot.currency == "USD"
    assert snapshot.is_eliminated is False
    assert snapshot.eliminated_at is None


