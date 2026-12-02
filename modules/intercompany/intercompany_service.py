"""Intercompany reconciliation and elimination engine (``22-intercompany.md``).

A group may only consolidate once every intercompany balance is matched. This
engine turns the rows of ``intercompany_transactions`` into:

1. a **reconciliation report** — per entity pair, what one side recorded against
   the other, the difference, and whether it is within tolerance;
2. an **elimination plan** — one entry per reconciled pair with the amount to
   eliminate and the transaction ids it covers.

Conventions
-----------
* Each entity records its own side of a transaction, so ``A -> B 1 000`` is A's
  receivable and ``B -> A 1 000`` is B's payable. They must be equal.
* A pair is canonicalised by sorted UUID so the report is stable; the
  ``first -> second`` amount is always the positive leg and ``second -> first``
  the mirror leg.
* Amounts compared are ``amount_in_group_ccy`` (already in the group's reporting
  currency), and every value is :class:`~decimal.Decimal` — ``float`` is never
  used.
* A difference above ``tolerance`` blocks consolidation:
  :meth:`ReconciliationReport.assert_reconciled` raises ``ValueError``.
* Eliminated transactions are excluded from the report and from the plan, so
  running the elimination twice is a no-op.

The computation is pure (snapshot in, snapshot out). The ``load_*`` helpers are
the only part that touches PostgreSQL; persisting eliminations belongs to the
intercompany logic layer, which owns the transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, Mapping, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from model.company import Company
from model.group import GroupMembership
from model.intercompany import IntercompanyTransaction
from modules.consolidation.translation_service import quantize_money

#: Document types an intercompany transaction may carry.
DOC_TYPES: Tuple[str, ...] = ("INVOICE", "PO", "JOURNAL", "LOAN", "DIVIDEND")

#: User-facing labels for the document types above.
DOC_TYPE_LABELS: Dict[str, str] = {
    "INVOICE": "Invoice",
    "PO": "Purchase Order",
    "JOURNAL": "Jurnal",
    "LOAN": "Pinjaman",
    "DIVIDEND": "Dividen",
}

ZERO = Decimal("0.0000")
#: Elimination of an ordinary balance (receivable vs payable).
KIND_BALANCE = "BALANCE"
#: Elimination of a dividend paid by one entity to another.
KIND_DIVIDEND = "DIVIDEND"


def _label(
    target_entity_id: UUID, labels: Optional[Mapping[UUID, str]]
) -> str:
    """Entity label for a message, falling back to the raw id."""
    if labels:
        return labels.get(target_entity_id, str(target_entity_id))
    return str(target_entity_id)


def pair_key(first: UUID, second: UUID) -> Tuple[UUID, UUID]:
    """Return the two entity ids in a stable (sorted) order."""
    return (first, second) if str(first) <= str(second) else (second, first)


@dataclass(frozen=True)
class IntercompanyEntry:
    """Snapshot of one ``intercompany_transactions`` row."""

    id: UUID
    group_id: UUID
    from_entity_id: UUID
    to_entity_id: UUID
    transaction_date: date
    doc_type: str
    doc_number: str
    amount: Decimal
    currency: str
    amount_in_group_ccy: Decimal
    is_eliminated: bool = False
    eliminated_at: Optional[datetime] = None


def entry_from_row(row: IntercompanyTransaction) -> IntercompanyEntry:
    """Convert an ORM row into a snapshot the pure layer can use."""
    return IntercompanyEntry(
        id=row.id,
        group_id=row.group_id,
        from_entity_id=row.from_entity_id,
        to_entity_id=row.to_entity_id,
        transaction_date=row.transaction_date,
        doc_type=row.doc_type,
        doc_number=row.doc_number,
        amount=row.amount,
        currency=row.currency,
        amount_in_group_ccy=row.amount_in_group_ccy,
        is_eliminated=bool(row.is_eliminated),
        eliminated_at=row.eliminated_at,
    )


@dataclass(frozen=True)
class ReconciliationLine:
    """Both sides of one entity pair and the difference between them."""

    first_entity_id: UUID
    second_entity_id: UUID
    first_to_second: Decimal
    second_to_first: Decimal
    difference: Decimal
    tolerance: Decimal
    transaction_count: int

    @property
    def is_reconciled(self) -> bool:
        """True when the difference is within tolerance."""
        return abs(self.difference) <= self.tolerance

    @property
    def balanced_amount(self) -> Decimal:
        """Amount both sides agree on (the smaller leg).

        With a non-zero tolerance one leg may be slightly larger; eliminating the
        smaller amount never removes more than both entities actually recorded.
        """
        return min(self.first_to_second, self.second_to_first)


@dataclass(frozen=True)
class ReconciliationReport:
    """Reconciliation of every entity pair of one group."""

    group_id: UUID
    lines: Tuple[ReconciliationLine, ...] = ()
    as_of_date: Optional[date] = None
    tolerance: Decimal = ZERO

    @property
    def is_reconciled(self) -> bool:
        """True when no pair has an unexplained difference."""
        return all(line.is_reconciled for line in self.lines)

    @property
    def unbalanced_lines(self) -> Tuple[ReconciliationLine, ...]:
        """Only the pairs that still need manual correction."""
        return tuple(line for line in self.lines if not line.is_reconciled)

    @property
    def difference_total(self) -> Decimal:
        """Absolute difference of every pair, summed."""
        return quantize_money(
            sum((abs(line.difference) for line in self.lines), ZERO)
        )

    @property
    def transaction_count(self) -> int:
        """Number of open transactions the report covers."""
        return sum(line.transaction_count for line in self.lines)

    def assert_reconciled(
        self, labels: Optional[Mapping[UUID, str]] = None
    ) -> None:
        """Raise ``ValueError`` when consolidation must stay blocked.

        ``22-intercompany.md``: an unresolved difference blocks consolidation
        until the source data is corrected. The message names every unbalanced
        pair so the user knows where to look.
        """
        if self.is_reconciled:
            return
        details = "; ".join(
            f"{_label(line.first_entity_id, labels)} <-> "
            f"{_label(line.second_entity_id, labels)} selisih "
            f"{line.difference} (keluar {line.first_to_second}, masuk "
            f"{line.second_to_first})"
            for line in self.unbalanced_lines[:5]
        )
        raise ValueError(
            "Rekonsiliasi intercompany belum seimbang: "
            f"{details}. Konsolidasi diblokir sampai selisih diselesaikan."
        )


@dataclass(frozen=True)
class EliminationEntry:
    """One pair-level elimination produced from a reconciled report."""

    first_entity_id: UUID
    second_entity_id: UUID
    kind: str
    amount: Decimal
    doc_types: Tuple[str, ...]
    transaction_ids: Tuple[UUID, ...]


@dataclass(frozen=True)
class EliminationPlan:
    """Every elimination to post, plus the rows it flags."""

    group_id: UUID
    entries: Tuple[EliminationEntry, ...] = ()
    as_of_date: Optional[date] = None

    @property
    def is_empty(self) -> bool:
        """True when there is nothing to eliminate."""
        return not self.entries

    @property
    def total_amount(self) -> Decimal:
        """Total amount eliminated across all pairs."""
        return quantize_money(sum((entry.amount for entry in self.entries), ZERO))

    @property
    def balance_amount(self) -> Decimal:
        """Amount eliminated from ordinary receivable/payable balances."""
        return quantize_money(
            sum(
                (
                    entry.amount
                    for entry in self.entries
                    if entry.kind == KIND_BALANCE
                ),
                ZERO,
            )
        )

    @property
    def dividend_amount(self) -> Decimal:
        """Amount eliminated from dividend pairs."""
        return quantize_money(
            sum(
                (
                    entry.amount
                    for entry in self.entries
                    if entry.kind == KIND_DIVIDEND
                ),
                ZERO,
            )
        )

    @property
    def balance_count(self) -> int:
        """Number of ordinary-balance pairs in the plan."""
        return sum(1 for entry in self.entries if entry.kind == KIND_BALANCE)

    @property
    def dividend_count(self) -> int:
        """Number of dividend pairs in the plan."""
        return sum(1 for entry in self.entries if entry.kind == KIND_DIVIDEND)

    @property
    def transaction_ids(self) -> Tuple[UUID, ...]:
        """Every transaction the plan covers, in stable order."""
        ids = [
            transaction_id
            for entry in self.entries
            for transaction_id in entry.transaction_ids
        ]
        return tuple(sorted(ids, key=str))


# ----------------------------------------------------------------------
# Pure calculation
# ----------------------------------------------------------------------
def _is_open(entry: IntercompanyEntry, as_of_date: Optional[date]) -> bool:
    """True when ``entry`` still participates in reconciliation."""
    if entry.is_eliminated:
        return False
    if as_of_date is not None and entry.transaction_date > as_of_date:
        return False
    return True


@dataclass
class _PairBucket:
    """Mutable accumulator used while grouping entries by entity pair."""

    first: Decimal = ZERO
    second: Decimal = ZERO
    count: int = 0


def build_reconciliation(
    group_id: UUID,
    entries: Sequence[IntercompanyEntry],
    *,
    as_of_date: Optional[date] = None,
    tolerance: Decimal = ZERO,
) -> ReconciliationReport:
    """Group open transactions by entity pair and compare both legs.

    Entries of another group, eliminated entries, and entries after
    ``as_of_date`` are ignored. A pair whose two legs differ by more than
    ``tolerance`` is reported as unbalanced.
    """
    if tolerance < ZERO:
        raise ValueError("Toleransi rekonsiliasi tidak boleh negatif.")

    buckets: Dict[Tuple[UUID, UUID], _PairBucket] = {}
    for entry in entries:
        if entry.group_id != group_id or not _is_open(entry, as_of_date):
            continue
        if entry.from_entity_id == entry.to_entity_id:
            continue
        first, second = pair_key(entry.from_entity_id, entry.to_entity_id)
        bucket = buckets.setdefault((first, second), _PairBucket())
        if entry.from_entity_id == first:
            bucket.first += entry.amount_in_group_ccy
        else:
            bucket.second += entry.amount_in_group_ccy
        bucket.count += 1

    lines: list[ReconciliationLine] = []
    for (first, second), bucket in sorted(
        buckets.items(), key=lambda item: (str(item[0][0]), str(item[0][1]))
    ):
        first_leg = quantize_money(bucket.first)
        second_leg = quantize_money(bucket.second)
        lines.append(
            ReconciliationLine(
                first_entity_id=first,
                second_entity_id=second,
                first_to_second=first_leg,
                second_to_first=second_leg,
                difference=quantize_money(first_leg - second_leg),
                tolerance=tolerance,
                transaction_count=bucket.count,
            )
        )

    return ReconciliationReport(
        group_id=group_id,
        lines=tuple(lines),
        as_of_date=as_of_date,
        tolerance=tolerance,
    )


def build_elimination_plan(
    report: ReconciliationReport, entries: Sequence[IntercompanyEntry]
) -> EliminationPlan:
    """Return one elimination entry per reconciled entity pair.

    The plan is only produced for a reconciled report; an unbalanced pair raises
    ``ValueError`` first, because eliminating a partial balance would misstate the
    consolidated statements. Ordinary balances and dividends are distinguished so
    a caller can post them to the right elimination account.
    """
    report.assert_reconciled()

    candidates = [
        entry
        for entry in entries
        if entry.group_id == report.group_id and _is_open(entry, report.as_of_date)
    ]

    plan_entries: list[EliminationEntry] = []
    for line in report.lines:
        matched = [
            entry
            for entry in candidates
            if pair_key(entry.from_entity_id, entry.to_entity_id)
            == (line.first_entity_id, line.second_entity_id)
        ]
        if not matched:
            continue
        doc_types = tuple(sorted({entry.doc_type for entry in matched}))
        plan_entries.append(
            EliminationEntry(
                first_entity_id=line.first_entity_id,
                second_entity_id=line.second_entity_id,
                kind=(
                    KIND_DIVIDEND
                    if doc_types == ("DIVIDEND",)
                    else KIND_BALANCE
                ),
                amount=line.balanced_amount,
                doc_types=doc_types,
                transaction_ids=tuple(
                    sorted((entry.id for entry in matched), key=str)
                ),
            )
        )

    return EliminationPlan(
        group_id=report.group_id,
        entries=tuple(plan_entries),
        as_of_date=report.as_of_date,
    )


# ----------------------------------------------------------------------
# Loaders (the only part that touches PostgreSQL)
# ----------------------------------------------------------------------
def load_entries(
    session: Session,
    group_id: UUID,
    as_of_date: Optional[date] = None,
    *,
    include_eliminated: bool = True,
) -> list[IntercompanyEntry]:
    """Return the active intercompany transactions of one group.

    ``include_eliminated`` keeps already eliminated rows for the history table;
    the reconciliation itself always ignores them.
    """
    stmt = select(IntercompanyTransaction).where(
        IntercompanyTransaction.group_id == group_id,
        IntercompanyTransaction.is_active.is_(True),
    )
    if not include_eliminated:
        stmt = stmt.where(IntercompanyTransaction.is_eliminated.is_(False))
    if as_of_date is not None:
        stmt = stmt.where(
            IntercompanyTransaction.transaction_date <= as_of_date
        )
    stmt = stmt.order_by(
        IntercompanyTransaction.transaction_date,
        IntercompanyTransaction.doc_number,
        IntercompanyTransaction.id,
    )
    return [
        entry_from_row(row)
        for row in session.scalars(stmt).all()
    ]


def load_member_entity_ids(
    session: Session, group_id: UUID, as_of_date: date
) -> frozenset[UUID]:
    """Entities that were members of ``group_id`` on ``as_of_date``.

    Both sides of an intercompany transaction must be members, otherwise the
    transaction is an ordinary external one and must not be eliminated
    (``22-intercompany.md``, rule 6).
    """
    stmt = select(GroupMembership.entity_id).where(
        GroupMembership.group_id == group_id,
        GroupMembership.is_active.is_(True),
        GroupMembership.effective_from <= as_of_date,
        or_(
            GroupMembership.effective_to.is_(None),
            GroupMembership.effective_to >= as_of_date,
        ),
    )
    return frozenset(session.scalars(stmt).all())


def load_entity_labels(
    session: Session, entries: Sequence[IntercompanyEntry]
) -> Dict[UUID, str]:
    """Map every entity mentioned by ``entries`` to a ``"CODE — Name"`` label."""
    ids = {entry.from_entity_id for entry in entries} | {
        entry.to_entity_id for entry in entries
    }
    if not ids:
        return {}
    rows = session.scalars(select(Company).where(Company.id.in_(ids))).all()
    return {row.id: f"{row.code} — {row.name}" for row in rows}


def validate_reconciliation(
    session: Session,
    group_id: UUID,
    as_of_date: Optional[date] = None,
    *,
    tolerance: Decimal = ZERO,
    labels: Optional[Mapping[UUID, str]] = None,
) -> ReconciliationReport:
    """Return the report, or raise when consolidation must stay blocked.

    This is the gate ``24-ownership-consolidation.md`` requires *before*
    consolidation: an unresolved intercompany difference raises ``ValueError``
    instead of letting the consolidation produce numbers.
    """
    entries = load_entries(session, group_id, as_of_date)
    report = build_reconciliation(
        group_id, entries, as_of_date=as_of_date, tolerance=tolerance
    )
    report.assert_reconciled(
        labels if labels is not None else load_entity_labels(session, entries)
    )
    return report


def mark_eliminated(
    session: Session,
    transaction_ids: Sequence[UUID],
    eliminated_at: Optional[datetime] = None,
) -> int:
    """Flag the planned transactions as eliminated and return how many changed.

    This is the persistence half of :func:`build_elimination_plan`. Only rows
    that are still open are touched, so running it twice is a no-op. The caller
    owns the session and its transaction; this helper never commits.
    """
    ids = tuple(transaction_ids)
    if not ids:
        return 0
    stamp = eliminated_at or datetime.now(timezone.utc)
    rows = session.scalars(
        select(IntercompanyTransaction).where(
            IntercompanyTransaction.id.in_(ids),
            IntercompanyTransaction.is_eliminated.is_(False),
        )
    ).all()
    for row in rows:
        row.is_eliminated = True
        row.eliminated_at = stamp
    return len(rows)


__all__ = [
    "DOC_TYPES",
    "DOC_TYPE_LABELS",
    "EliminationEntry",
    "EliminationPlan",
    "IntercompanyEntry",
    "KIND_BALANCE",
    "KIND_DIVIDEND",
    "ReconciliationLine",
    "ReconciliationReport",
    "ZERO",
    "build_elimination_plan",
    "build_reconciliation",
    "entry_from_row",
    "load_entries",
    "load_entity_labels",
    "load_member_entity_ids",
    "mark_eliminated",
    "pair_key",
    "validate_reconciliation",
]



