"""Two-level period closing and consolidation snapshots (``23-period-closing.md``).

Closing happens at two levels:

* **Entity** — one legal entity closes its own books. Ordinary postings stop;
  only adjustment journals may follow until the period is locked.
* **Group** — the consolidation group closes only after **every** member entity
  is already ``CLOSED``. The run translates the members, eliminates reconciled
  intercompany pairs, freezes a :class:`~model.consolidation.ConsolidationSnapshot`
  per member, and finally records the group status.

Status contract
---------------
``OPEN``    ordinary postings are allowed;
``CLOSED``  ordinary postings are refused, adjustment journals are allowed;
``LOCKED``  nothing may change — corrections belong to the next period.

The functions receive a caller-owned :class:`~sqlalchemy.orm.Session` and never
commit. They return frozen dataclass snapshots, not ORM objects, so a caller can
close the session and still read the result.

Ownership and balances are read across companies by design; access is decided by
the group permission catalog plus ``core.permissions`` (the tables carry no
``company_id``/``branch_id``). The ``# scope-exempt`` markers below record that
decision for the executable scope-contract test.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from model.accounting import JournalEntry
from model.auth import AuditLog
from model.base import ClosingStatus, DocumentStatus
from model.company import Company
from model.consolidation import ConsolidationSnapshot, PeriodClosing
from model.group import GroupMembership, ReportingGroup
from model.inventory import StockOpname
from model.purchasing import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseRequest,
    VendorBill,
)
from model.sales import (
    CustomerInvoice,
    DeliveryOrder,
    Quotation,
    SalesOrder,
)
from modules.consolidation import (
    consolidation_service,
    psak65_service,
    translation_service,
)
from modules.group import group_service

#: ``PeriodClosing.scope_type`` values.
SCOPE_ENTITY = "ENTITY"
SCOPE_GROUP = "GROUP"
SCOPE_TYPES = (SCOPE_ENTITY, SCOPE_GROUP)

#: Statuses that refuse an ordinary posting (``CLOSED`` still takes adjustments).
POSTING_BLOCKED = frozenset({ClosingStatus.CLOSED, ClosingStatus.LOCKED})

#: Journal statuses that are still an *open transaction*: the entry exists but
#: has not reached the ledger yet. ``DRAFT`` is the only unposted journal state
#: in ``DocumentStatus``.
OPEN_TRANSACTION_STATUSES = frozenset({DocumentStatus.DRAFT})

#: Operational document statuses that still block closing (``DRAFT``).
DRAFT_DOCUMENT_STATUSES = frozenset({DocumentStatus.DRAFT})

#: Combined set, kept for callers that only need one predicate.
OPEN_DOCUMENT_STATUSES = OPEN_TRANSACTION_STATUSES | DRAFT_DOCUMENT_STATUSES

#: Kinds reported by :class:`PendingDocument`.
KIND_TRANSACTION = "TRANSAKSI"
KIND_DOCUMENT = "DOKUMEN"

#: ``PeriodClosing.period`` shape, mirrored by the database check constraint.
PERIOD_PATTERN = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class DocumentSource:
    """One table that can hold a pending row for a period."""

    model: type
    date_field: str
    label: str
    kind: str = KIND_DOCUMENT


#: Journal entries that are still open transactions.
TRANSACTION_SOURCES: Tuple[DocumentSource, ...] = (
    DocumentSource(
        JournalEntry, "entry_date", "jurnal umum", KIND_TRANSACTION
    ),
)

#: Operational documents that are still drafts.
DRAFT_DOCUMENT_SOURCES: Tuple[DocumentSource, ...] = (
    DocumentSource(Quotation, "quotation_date", "quotation"),
    DocumentSource(SalesOrder, "order_date", "sales order"),
    DocumentSource(DeliveryOrder, "delivery_date", "delivery order"),
    DocumentSource(CustomerInvoice, "invoice_date", "invoice pelanggan"),
    DocumentSource(PurchaseRequest, "request_date", "purchase request"),
    DocumentSource(PurchaseOrder, "order_date", "purchase order"),
    DocumentSource(GoodsReceipt, "receipt_date", "goods receipt"),
    DocumentSource(VendorBill, "bill_date", "vendor bill"),
    DocumentSource(StockOpname, "opname_date", "stock opname"),
)

#: Every source checked before an entity is allowed to close.
DOCUMENT_SOURCES: Tuple[DocumentSource, ...] = (
    TRANSACTION_SOURCES + DRAFT_DOCUMENT_SOURCES
)


@dataclass(frozen=True)
class PendingDocument:
    """A pending transaction or draft document that blocks closing."""

    label: str
    count: int
    #: ``TRANSAKSI`` for an open journal, ``DOKUMEN`` for a draft document.
    kind: str = KIND_DOCUMENT

    @property
    def is_transaction(self) -> bool:
        """True when the pending row is an open journal entry."""
        return self.kind == KIND_TRANSACTION


@dataclass(frozen=True)
class ClosingRecord:
    """Plain snapshot of one :class:`~model.consolidation.PeriodClosing` row."""

    id: UUID
    scope_type: str
    scope_id: UUID
    period: str
    status: ClosingStatus
    closed_by: Optional[UUID]
    closed_at: Optional[datetime]
    notes: Optional[str]

    @property
    def is_locked(self) -> bool:
        """True when the period can never change again."""
        return self.status is ClosingStatus.LOCKED


@dataclass(frozen=True)
class SnapshotRecord:
    """Plain snapshot of one consolidation row for one member entity."""

    entity_id: UUID
    effective_pct: Decimal
    balances: dict


@dataclass(frozen=True)
class GroupClosingResult:
    """Everything a group closing produced for one period."""

    group_id: UUID
    period: str
    closing: ClosingRecord
    snapshots: Tuple[SnapshotRecord, ...]
    consolidation: Optional["consolidation_service.ConsolidationResult"] = None
    nci: Optional["psak65_service.GroupNci"] = None
    goodwill: Optional["psak65_service.GroupGoodwill"] = None

    @property
    def member_count(self) -> int:
        """Number of member entities frozen into the snapshot."""
        return len(self.snapshots)


@dataclass(frozen=True)
class RestatementPlan:
    """Where a correction for a closed period must be booked."""

    scope_type: str
    scope_id: UUID
    #: The closed/locked period being corrected.
    source_period: str
    #: The following period, which must still be ``OPEN``.
    target_period: str


# ----------------------------------------------------------------------
# Status and period helpers (pure, no database)
# ----------------------------------------------------------------------
def normalize_scope_type(scope_type: str) -> str:
    """Return ``ENTITY`` or ``GROUP`` in upper case.

    Raises:
        ValueError: When the value is neither.
    """
    value = (scope_type or "").strip().upper()
    if value not in SCOPE_TYPES:
        raise ValueError("Cakupan closing harus ENTITY atau GROUP.")
    return value


def validate_period(period: str) -> str:
    """Return the period unchanged while proving it is ``YYYY-MM``.

    The strict pattern matters: ``datetime.strptime`` alone also accepts
    ``2026-3``, which would create a second key for the same month.

    Raises:
        ValueError: When the period is malformed.
    """
    raw = (period or "").strip()
    if not PERIOD_PATTERN.match(raw):
        raise ValueError(
            "Periode harus dalam format YYYY-MM (mis. 2026-03)."
        )
    translation_service.period_bounds(raw)
    return raw


def next_period(period: str) -> str:
    """Return the month after ``period`` (``2026-12`` -> ``2027-01``)."""
    start, _ = translation_service.period_bounds(validate_period(period))
    if start.month == 12:
        return f"{start.year + 1:04d}-01"
    return f"{start.year:04d}-{start.month + 1:02d}"


def period_of_date(value: date) -> str:
    """Return the ``YYYY-MM`` period a calendar date belongs to."""
    return f"{value.year:04d}-{value.month:02d}"


def check_posting_allowed(
    status: ClosingStatus, *, is_adjustment: bool = False, period: str = ""
) -> None:
    """Refuse a posting that the period status does not allow.

    ``OPEN`` accepts everything, ``CLOSED`` accepts only an adjustment journal,
    and ``LOCKED`` accepts nothing. The rule is pure so it can be unit-tested
    and reused by every journaling module.

    Raises:
        ValueError: When the posting is not allowed.
    """
    label = f"Periode {period}" if period else "Periode"
    if status is ClosingStatus.LOCKED:
        raise ValueError(
            f"{label} sudah LOCKED dan tidak dapat diubah sama sekali."
        )
    if status is ClosingStatus.CLOSED and not is_adjustment:
        raise ValueError(
            f"{label} sudah CLOSED; hanya jurnal penyesuaian yang diizinkan."
        )


def check_closable(status: ClosingStatus, *, period: str = "") -> None:
    """Refuse to close a period that is already locked.

    Raises:
        ValueError: When the status is ``LOCKED``.
    """
    if status is ClosingStatus.LOCKED:
        label = f"Periode {period}" if period else "Periode"
        raise ValueError(f"{label} sudah LOCKED dan tidak dapat ditutup ulang.")


# ----------------------------------------------------------------------
# Reads
# ----------------------------------------------------------------------
def _to_closing_record(record: PeriodClosing) -> ClosingRecord:
    """Copy a ``PeriodClosing`` row into a detached snapshot."""
    return ClosingRecord(
        id=record.id,
        scope_type=record.scope_type,
        scope_id=record.scope_id,
        period=record.period,
        status=ClosingStatus(record.status),
        closed_by=record.closed_by,
        closed_at=record.closed_at,
        notes=record.notes,
    )


def _to_snapshot_record(record: ConsolidationSnapshot) -> SnapshotRecord:
    """Copy a ``ConsolidationSnapshot`` row into a detached snapshot."""
    return SnapshotRecord(
        entity_id=record.entity_id,
        effective_pct=Decimal(record.effective_pct),
        balances=dict(record.balances or {}),
    )


def _pending_closing(
    session: Session,
    scope_type: str,
    scope_id: UUID,
    period: str,
) -> Optional[PeriodClosing]:
    """Return an unflushed closing row that matches the query.

    ``core.database.get_db_session`` only commits when the session still holds
    a pending change, so the service deliberately never calls ``flush()``. A
    caller that closes several scopes in one transaction (entity close followed
    by group close) would therefore miss its own new rows in a plain query; this
    lookup checks the unit of work first.
    """
    for record in list(session.new) + list(session.dirty):
        if not isinstance(record, PeriodClosing):
            continue
        if (
            record.scope_type == scope_type
            and record.scope_id == scope_id
            and record.period == period
        ):
            return record
    return None


def get_closing(
    session: Session,
    scope_type: str,
    scope_id: UUID,
    period: str,
    *,
    for_update: bool = False,
) -> Optional[PeriodClosing]:
    """Return the closing row for one scope and period (``None`` when OPEN).

    ``for_update=True`` locks the row for the rest of the caller's transaction,
    so two concurrent closings cannot both believe the period is still open.
    """
    # scope-exempt: status periode bersifat global per entitas/grup dan tidak
    # memiliki company_id/branch_id; akses dikontrol katalog permission grup.
    normalized_scope = normalize_scope_type(scope_type)
    normalized_period = validate_period(period)
    pending = _pending_closing(
        session, normalized_scope, scope_id, normalized_period
    )
    if pending is not None:
        return pending
    stmt = select(PeriodClosing).where(

        PeriodClosing.scope_type == normalized_scope,
        PeriodClosing.scope_id == scope_id,
        PeriodClosing.period == normalized_period,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return session.scalars(stmt).first()


def period_status(
    session: Session, scope_type: str, scope_id: UUID, period: str
) -> ClosingStatus:
    """Return the status of a period; no row means ``OPEN``."""
    record = get_closing(session, scope_type, scope_id, period)
    if record is None:
        return ClosingStatus.OPEN
    return ClosingStatus(record.status)


def assert_can_post(
    session: Session,
    scope_type: str,
    scope_id: UUID,
    period: str,
    *,
    is_adjustment: bool = False,
) -> None:
    """Refuse a journal posting that the period status forbids.

    Call this from every journaling path before writing. ``OPEN`` always passes,
    ``CLOSED`` passes only for an adjustment journal, and ``LOCKED`` never
    passes.

    Raises:
        ValueError: With a user-facing message naming the period and status.
    """
    status = period_status(session, scope_type, scope_id, period)
    check_posting_allowed(
        status, is_adjustment=is_adjustment, period=validate_period(period)
    )


def assert_period_open(
    session: Session, scope_type: str, scope_id: UUID, period: str
) -> None:
    """Refuse every posting unless the period is still ``OPEN``.

    Raises:
        ValueError: When the period is ``CLOSED`` or ``LOCKED``.
    """
    status = period_status(session, scope_type, scope_id, period)
    if status is not ClosingStatus.OPEN:
        raise ValueError(
            f"Periode {validate_period(period)} sudah {status.value}; "
            "tidak menerima posting biasa."
        )


def assert_period_mutable(
    session: Session, scope_type: str, scope_id: UUID, period: str
) -> None:
    """Refuse a change to an existing row in a closed or locked period.

    Creating an *adjustment* journal in a ``CLOSED`` period is allowed (use
    :func:`assert_can_post` with ``is_adjustment=True``), but editing or
    deleting an already posted journal is not. ``LOCKED`` refuses everything.

    Raises:
        ValueError: When the period is ``CLOSED`` or ``LOCKED``.
    """
    normalized_period = validate_period(period)
    status = period_status(session, scope_type, scope_id, normalized_period)
    if status is ClosingStatus.LOCKED:
        raise ValueError(
            f"Periode {normalized_period} sudah LOCKED; data tidak dapat "
            "diubah sama sekali."
        )
    if status is ClosingStatus.CLOSED:
        raise ValueError(
            f"Periode {normalized_period} sudah CLOSED; jurnal yang sudah "
            "ada tidak dapat diubah. Buat jurnal penyesuaian/restatement "
            "pada periode berikutnya."
        )


def _pending_from_sources(
    session: Session,
    target_entity_id: UUID,
    period: str,
    sources: Tuple[DocumentSource, ...],
    statuses: frozenset,
) -> Tuple[PendingDocument, ...]:
    """Count the rows of ``sources`` still in one of ``statuses``."""
    # scope-exempt: pemeriksaan closing untuk satu entitas eksplisit; entitas
    # adalah argumen domain dan akses dikontrol pemanggil (permission grup).
    start, end = translation_service.period_bounds(validate_period(period))
    pending_statuses = tuple(statuses)
    pending: list[PendingDocument] = []
    for source in sources:
        date_column = getattr(source.model, source.date_field)
        stmt = (
            select(func.count())
            .select_from(source.model)
            .where(
                source.model.company_id == target_entity_id,
                date_column >= start,
                date_column <= end,
                source.model.status.in_(pending_statuses),
            )
        )
        count = int(session.scalar(stmt) or 0)
        if count:
            pending.append(
                PendingDocument(
                    label=source.label, count=count, kind=source.kind
                )
            )
    return tuple(pending)


def open_transactions(
    session: Session, target_entity_id: UUID, period: str
) -> Tuple[PendingDocument, ...]:
    """Return the journals that are still open transactions in the period.

    An open transaction is a journal entry in ``DRAFT``: it exists but has not
    reached the ledger, so closing now would leave it outside the closed books.
    """
    return _pending_from_sources(
        session,
        target_entity_id,
        period,
        TRANSACTION_SOURCES,
        OPEN_TRANSACTION_STATUSES,
    )


def draft_documents(
    session: Session, target_entity_id: UUID, period: str
) -> Tuple[PendingDocument, ...]:
    """Return the operational documents still in ``DRAFT`` in the period."""
    return _pending_from_sources(
        session,
        target_entity_id,
        period,
        DRAFT_DOCUMENT_SOURCES,
        DRAFT_DOCUMENT_STATUSES,
    )


def pending_documents(
    session: Session, target_entity_id: UUID, period: str
) -> Tuple[PendingDocument, ...]:
    """Return every open transaction and draft document blocking closing."""
    return open_transactions(session, target_entity_id, period) + draft_documents(
        session, target_entity_id, period
    )


def _render_pending(items: Tuple[PendingDocument, ...]) -> str:
    """Render ``label count`` pairs for a user-facing message."""
    return ", ".join(f"{item.label} {item.count}" for item in items)


def assert_entity_closable(
    session: Session,
    target_entity_id: UUID,
    period: str,
    *,
    entity_code: Optional[str] = None,
) -> None:
    """Refuse an entity closing while transactions/documents are still open.

    This is the validation half of :func:`close_entity_period`, exposed so any
    caller can check first. ``OPEN`` transactions are unposted journals;
    ``DRAFT`` documents are the operational documents of the period.

    Raises:
        ValueError: When at least one row is still pending, with a message that
            separates ``transaksi OPEN`` from ``dokumen DRAFT``.
    """
    normalized_period = validate_period(period)
    pending = pending_documents(session, target_entity_id, normalized_period)
    if not pending:
        return

    transactions = tuple(item for item in pending if item.is_transaction)
    documents = tuple(item for item in pending if not item.is_transaction)
    parts: list[str] = []
    if transactions:
        parts.append(
            "transaksi OPEN (jurnal DRAFT: "
            f"{_render_pending(transactions)})"
        )
    if documents:
        parts.append(f"dokumen DRAFT ({_render_pending(documents)})")
    label = f"Entitas '{entity_code}'" if entity_code else "Entitas"
    raise ValueError(
        f"{label} belum dapat ditutup pada periode {normalized_period}: "
        + "; ".join(parts)
        + "."
    )


# ----------------------------------------------------------------------
# Group perimeter and snapshot inputs
# ----------------------------------------------------------------------
def _load_group(session: Session, group_id: UUID) -> ReportingGroup:
    """Return an active reporting group or raise a user-facing error."""
    # scope-exempt: grup konsolidasi bersifat global (tanpa company_id/branch_id)
    # dan akses dikontrol katalog permission grup.
    group = session.get(ReportingGroup, group_id)
    if group is None or not group.is_active:
        raise ValueError("Grup konsolidasi tidak ditemukan atau tidak aktif.")
    return group


def group_member_ids(
    session: Session, group_id: UUID, period: str
) -> Tuple[UUID, ...]:
    """Entity ids whose membership overlaps ``period``.

    This is the closing perimeter: the same set of members the translation
    engine consolidates. An empty perimeter is an error, never an empty close.
    """
    start, end = translation_service.period_bounds(validate_period(period))
    stmt = (
        select(GroupMembership.entity_id)
        .where(
            GroupMembership.group_id == group_id,
            GroupMembership.is_active.is_(True),
            GroupMembership.effective_from <= end,
            or_(
                GroupMembership.effective_to.is_(None),
                GroupMembership.effective_to >= start,
            ),
        )
        .distinct()
    )
    entity_ids = tuple(sorted(set(session.scalars(stmt).all()), key=str))
    if not entity_ids:
        raise ValueError(
            f"Grup belum punya anggota aktif pada periode {validate_period(period)}."
        )
    return entity_ids


def member_closing_statuses(
    session: Session, group_id: UUID, period: str
) -> Tuple[Tuple[UUID, ClosingStatus], ...]:
    """Return ``(entity_id, status)`` for every member of the group.

    A member without a ``period_closings`` row is ``OPEN`` — that is the value
    :func:`close_group_period` rejects.
    """
    normalized_period = validate_period(period)
    return tuple(
        (
            entity_id,
            period_status(session, SCOPE_ENTITY, entity_id, normalized_period),
        )
        for entity_id in group_member_ids(session, group_id, normalized_period)
    )


def _entity_labels(
    session: Session, entity_ids: Tuple[UUID, ...]
) -> dict:
    """Map entity id to a ``code - name`` label for error messages."""
    if not entity_ids:
        return {}
    rows = session.execute(
        select(Company.id, Company.code, Company.name).where(
            Company.id.in_(entity_ids)
        )
    ).all()
    return {row[0]: f"{row[1]} - {row[2]}" for row in rows}


def assert_group_closable(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    group_code: Optional[str] = None,
) -> Tuple[UUID, ...]:
    """Refuse a group closing while any member entity is still open.

    ``23-period-closing.md`` requires **every** member entity to be ``CLOSED``
    before the group may close; a locked entity counts because it is closed and
    cannot change anymore. An entity without a closing row is ``OPEN``.

    Returns:
        The member entity ids, so the caller can reuse the validated perimeter.

    Raises:
        ValueError: When the group is missing/inactive or at least one member is
            not closed, naming every offending entity and its status.
    """
    normalized_period = validate_period(period)
    group = _load_group(session, group_id)
    member_ids = group_member_ids(session, group.id, normalized_period)
    open_members = [
        (entity_id, status)
        for entity_id, status in member_closing_statuses(
            session, group.id, normalized_period
        )
        if status not in (ClosingStatus.CLOSED, ClosingStatus.LOCKED)
    ]
    if not open_members:
        return member_ids

    labels = _entity_labels(
        session, tuple(entity_id for entity_id, _ in open_members)
    )
    rendered = ", ".join(
        f"{labels.get(entity_id, str(entity_id))} ({status.value})"
        for entity_id, status in open_members
    )
    code = group_code or group.code
    raise ValueError(
        f"Closing grup '{code}' ditolak: entitas berikut belum CLOSED pada "
        f"periode {normalized_period}: {rendered}."
    )


def _membership_rows(
    session: Session, group_id: UUID, period: str
) -> Tuple[GroupMembership, ...]:
    """Return every membership row that overlaps ``period``."""
    start, end = translation_service.period_bounds(validate_period(period))
    stmt = (
        select(GroupMembership)
        .where(
            GroupMembership.group_id == group_id,
            GroupMembership.is_active.is_(True),
            GroupMembership.effective_from <= end,
            or_(
                GroupMembership.effective_to.is_(None),
                GroupMembership.effective_to >= start,
            ),
        )
        .order_by(GroupMembership.effective_from)
    )
    return tuple(session.scalars(stmt).all())


def _latest_membership(
    rows: Tuple[GroupMembership, ...], target_entity_id: UUID
) -> Optional[GroupMembership]:
    """Return the newest membership row of ``target_entity_id`` (or ``None``)."""
    latest: Optional[GroupMembership] = None
    for row in rows:
        if row.entity_id != target_entity_id:
            continue
        if latest is None or row.effective_from > latest.effective_from:
            latest = row
    return latest


def _effective_pct(
    session: Session,
    group_id: UUID,
    as_of_date,
    target_entity_id: UUID,
    membership: Optional[GroupMembership],
) -> Decimal:
    """Effective group ownership of one member at closing time.

    A root member (no parent inside the group) carries its own membership
    percentage. A member held through a chain is walked by
    :func:`modules.group.group_service.calculate_effective_ownership`, which
    aggregates every path and rejects a cross-holding.
    """
    if membership is None:
        # The translation engine only returns members, so a missing row means
        # the perimeter changed inside the same transaction.
        raise ValueError(
            f"Keanggotaan entitas {target_entity_id} pada grup tidak ditemukan."
        )
    if membership.parent_entity_id is None:
        return group_service.quantize_pct(membership.ownership_pct)

    effective = group_service.calculate_effective_ownership(
        session, group_id, target_entity_id, as_of_date
    )
    if effective == group_service.ZERO:
        raise ValueError(
            f"Kepemilikan efektif entitas {target_entity_id} tidak dapat "
            "dihitung; periksa rantai group_memberships."
        )
    return effective


def snapshot_balances(
    result: translation_service.TranslationResult,
) -> dict:
    """Flatten a translated trial balance into ``{code: decimal_string}``.

    Money is serialised as a string so the JSON column never stores a ``float``
    and keeps the exact ``Numeric(18, 4)`` value.
    """
    balances: dict = {}
    for bucket in (result.balance_sheet, result.income_statement, result.equity):
        for code, amount in bucket.items():
            current = Decimal(balances.get(code, "0"))
            balances[code] = str(
                translation_service.quantize_money(current + Decimal(amount))
            )
    balances[translation_service.TRANSLATION_RESERVE_ACCOUNT] = str(
        translation_service.quantize_money(result.translation_reserve)
    )
    return balances


def load_snapshots(
    session: Session, group_id: UUID, period: str
) -> Tuple[SnapshotRecord, ...]:
    """Return the stored consolidation snapshots of one group and period."""
    normalized_period = validate_period(period)
    stmt = (
        select(ConsolidationSnapshot)
        .where(
            ConsolidationSnapshot.group_id == group_id,
            ConsolidationSnapshot.period == normalized_period,
        )
        .order_by(ConsolidationSnapshot.entity_id)
    )
    rows = list(session.scalars(stmt).all())
    known = {row.entity_id for row in rows}
    for pending in list(session.new) + list(session.dirty):
        if not isinstance(pending, ConsolidationSnapshot):
            continue
        if (
            pending.group_id == group_id
            and pending.period == normalized_period
            and pending.entity_id not in known
        ):
            rows.append(pending)
            known.add(pending.entity_id)
    rows.sort(key=lambda row: str(row.entity_id))
    return tuple(_to_snapshot_record(row) for row in rows)


# ----------------------------------------------------------------------
# Audit trail
# ----------------------------------------------------------------------
def _write_audit(
    session: Session,
    record: PeriodClosing,
    action: str,
    user_id: Optional[UUID],
    payload: dict,
) -> None:
    """Append one ``audit_logs`` row for a closing/locking action."""
    session.add(
        AuditLog(
            table_name="period_closings",
            record_id=record.id,
            action=action,
            new_values=json.dumps(payload, default=str, sort_keys=True),
            user_id=user_id,
        )
    )


# ----------------------------------------------------------------------
# Level 1 — close one entity
# ----------------------------------------------------------------------
def close_entity_period(
    session: Session,
    target_entity_id: UUID,
    period: str,
    user_id: Optional[UUID] = None,
    *,
    notes: Optional[str] = None,
) -> ClosingRecord:
    """Close one entity's books for ``period``.

    The entity is closed only when it has no draft journal and no draft
    operational document in the period. Closing an already closed period is a
    no-op (the existing row is returned); a locked period is refused.

    Args:
        session: Caller-owned session; the function never commits.
        target_entity_id: Legal entity whose books are closed (a domain argument,
            not the active context; access is decided by the caller).
        period: ``YYYY-MM`` period.
        user_id: Optional user recorded as ``closed_by``.
        notes: Optional closing note.

    Raises:
        ValueError: When the entity is missing, a draft remains, or the period
            is locked.
    """
    # scope-exempt: closing lintas entitas; entitas adalah argumen domain dan
    # akses dikontrol katalog permission grup, bukan company_id aktif.
    entity = session.get(Company, target_entity_id)
    if entity is None or not entity.is_active:
        raise ValueError("Entitas tidak ditemukan atau tidak aktif.")

    normalized_period = validate_period(period)
    existing = get_closing(
        session, SCOPE_ENTITY, target_entity_id, normalized_period, for_update=True
    )
    current = ClosingStatus.OPEN if existing is None else ClosingStatus(
        existing.status
    )
    if current is ClosingStatus.CLOSED:
        return _to_closing_record(existing)
    check_closable(current, period=normalized_period)
    # Refuse while an open transaction or a draft document remains.
    assert_entity_closable(
        session,
        target_entity_id,
        normalized_period,
        entity_code=entity.code,
    )

    if existing is None:
        existing = PeriodClosing(
            id=uuid4(),
            scope_type=SCOPE_ENTITY,
            scope_id=target_entity_id,
            period=normalized_period,
            status=ClosingStatus.CLOSED,
        )
        session.add(existing)
    else:
        existing.status = ClosingStatus.CLOSED
    existing.closed_by = user_id
    existing.closed_at = datetime.now(timezone.utc)
    existing.notes = (notes or "").strip() or None
    _write_audit(
        session,
        existing,
        "CLOSE",
        user_id,
        {
            "scope_type": SCOPE_ENTITY,
            "scope_id": target_entity_id,
            "period": normalized_period,
            "status": ClosingStatus.CLOSED.value,
            "notes": existing.notes,
        },
    )
    return _to_closing_record(existing)


def lock_period(
    session: Session,
    scope_type: str,
    scope_id: UUID,
    period: str,
    *,
    user_id: Optional[UUID] = None,
) -> ClosingRecord:
    """Move a ``CLOSED`` period to ``LOCKED``.

    Locking is irreversible: after this call no posting, adjustment, or second
    closing is accepted. An ``OPEN`` period cannot be locked directly, and a
    second lock call is a no-op.

    Raises:
        ValueError: When the period was never closed or is still ``OPEN``.
    """
    normalized_scope = normalize_scope_type(scope_type)
    normalized_period = validate_period(period)
    record = get_closing(
        session, normalized_scope, scope_id, normalized_period, for_update=True
    )
    if record is None:
        raise ValueError(
            f"Periode {normalized_period} belum ditutup; tutup periode "
            "sebelum menguncinya."
        )
    if record.status is ClosingStatus.LOCKED:
        return _to_closing_record(record)
    if record.status is not ClosingStatus.CLOSED:
        raise ValueError(
            f"Periode {normalized_period} masih {record.status.value}; "
            "hanya periode CLOSED yang dapat dikunci."
        )
    record.status = ClosingStatus.LOCKED
    _write_audit(
        session,
        record,
        "LOCK",
        user_id,
        {
            "scope_type": normalized_scope,
            "scope_id": scope_id,
            "period": normalized_period,
            "status": ClosingStatus.LOCKED.value,
        },
    )
    return _to_closing_record(record)


# ----------------------------------------------------------------------
# Snapshot persistence
# ----------------------------------------------------------------------
def _pending_snapshot(
    session: Session, group_id: UUID, period: str, target_entity_id: UUID
) -> Optional[ConsolidationSnapshot]:
    """Return an unflushed snapshot row, or ``None``.

    The same reason as :func:`_pending_closing`: the service never flushes, so a
    second ``save_consolidation_snapshot`` call in one transaction must find the
    row it added itself instead of inserting a duplicate.
    """
    for record in list(session.new) + list(session.dirty):
        if not isinstance(record, ConsolidationSnapshot):
            continue
        if (
            record.group_id == group_id
            and record.period == period
            and record.entity_id == target_entity_id
        ):
            return record
    return None


def save_consolidation_snapshot(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    translation: Optional[translation_service.GroupTranslation] = None,
) -> Tuple[SnapshotRecord, ...]:
    """Freeze ownership and translated balances for every member of a group.

    A row is inserted per member or updated when the group/period/entity already
    has one, so re-running the closing after a failure (or refreshing a stale
    snapshot) never violates the unique constraint. ``balances`` keeps every
    account line plus the translation reserve, in the group's reporting
    currency.

    Args:
        session: Caller-owned session; the function never commits.
        group_id: Reporting group being consolidated.
        period: ``YYYY-MM`` period.
        translation: An already translated group. When omitted the engine runs
            :func:`modules.consolidation.translation_service.translate_group`.

    Raises:
        ValueError: When the group is missing/inactive, has no member, a rate
            is missing, or an ownership path cannot be valued.
    """
    normalized_period = validate_period(period)
    group = _load_group(session, group_id)
    if translation is None:
        translation = translation_service.translate_group(
            session, group.id, normalized_period
        )

    _, period_end = translation_service.period_bounds(normalized_period)
    memberships = _membership_rows(session, group.id, normalized_period)
    saved: list[SnapshotRecord] = []

    for member in translation.members:
        membership = _latest_membership(memberships, member.entity_id)
        effective = _effective_pct(
            session,
            group.id,
            period_end,
            member.entity_id,
            membership,
        )
        balances = snapshot_balances(member.result)

        existing = _pending_snapshot(
            session, group.id, normalized_period, member.entity_id
        )
        if existing is None:
            existing = session.scalars(
                select(ConsolidationSnapshot).where(
                    ConsolidationSnapshot.group_id == group.id,
                    ConsolidationSnapshot.period == normalized_period,
                    ConsolidationSnapshot.entity_id == member.entity_id,
                )
            ).first()
        if existing is None:
            existing = ConsolidationSnapshot(
                group_id=group.id,
                period=normalized_period,
                entity_id=member.entity_id,
                effective_pct=effective,
                balances=balances,
            )
            session.add(existing)
        else:
            existing.effective_pct = effective
            existing.balances = balances
        saved.append(_to_snapshot_record(existing))

    return tuple(saved)


# ----------------------------------------------------------------------
# Level 2 — close the group
# ----------------------------------------------------------------------
def close_group_period(
    session: Session,
    group_id: UUID,
    period: str,
    user_id: Optional[UUID] = None,
    *,
    notes: Optional[str] = None,
    tolerance: Decimal = translation_service.ZERO,
    apply_eliminations: bool = True,
) -> GroupClosingResult:
    """Close a group period after every member entity is closed.

    The sequence is the one mandated by ``23-period-closing.md``:

    1. verify every member entity is ``CLOSED`` (or stricter ``LOCKED``),
    2. run the consolidation pipeline (reconciliation gate, translation,
       elimination),
    3. freeze ownership and balances into ``consolidation_snapshots``,
    4. record the group ``PeriodClosing`` as ``CLOSED``.

    A group that is already ``CLOSED`` is returned as a no-op together with its
    stored snapshots; a ``LOCKED`` group is refused.

    Args:
        session: Caller-owned session; the function never commits.
        group_id: Reporting group being closed.
        period: ``YYYY-MM`` period.
        user_id: Optional user recorded as ``closed_by``.
        notes: Optional closing note.
        tolerance: Accepted intercompany difference per entity pair.
        apply_eliminations: When ``False`` the elimination plan is built but no
            transaction is flagged (safe preview).

    Raises:
        ValueError: When the group is missing/inactive, a member is still OPEN,
            the intercompany reconciliation is unbalanced, or a required rate
            is missing.
    """
    normalized_period = validate_period(period)
    group = _load_group(session, group_id)

    existing = get_closing(
        session, SCOPE_GROUP, group.id, normalized_period, for_update=True
    )
    current = ClosingStatus.OPEN if existing is None else ClosingStatus(
        existing.status
    )
    if current is ClosingStatus.CLOSED:
        return GroupClosingResult(
            group_id=group.id,
            period=normalized_period,
            closing=_to_closing_record(existing),
            snapshots=load_snapshots(session, group.id, normalized_period),
            nci=psak65_service.calculate_group_nci(
                session, group.id, normalized_period, persist=False
            ),
            goodwill=psak65_service.calculate_group_goodwill(
                session, group.id, normalized_period, persist=False
            ),
        )
    check_closable(current, period=normalized_period)

    # Level 1 gate: every member entity must already be CLOSED (or LOCKED).
    assert_group_closable(
        session, group.id, normalized_period, group_code=group.code
    )

    consolidation = consolidation_service.prepare_consolidation(
        session,
        group.id,
        normalized_period,
        tolerance=tolerance,
        apply_eliminations=apply_eliminations,
    )
    nci = psak65_service.calculate_group_nci(
        session,
        group.id,
        normalized_period,
        translation=consolidation.translation,
    )
    goodwill = psak65_service.calculate_group_goodwill(
        session, group.id, normalized_period
    )
    snapshots = save_consolidation_snapshot(
        session,
        group.id,
        normalized_period,
        translation=consolidation.translation,
    )

    if existing is None:
        existing = PeriodClosing(
            id=uuid4(),
            scope_type=SCOPE_GROUP,
            scope_id=group.id,
            period=normalized_period,
            status=ClosingStatus.CLOSED,
        )
        session.add(existing)
    else:
        existing.status = ClosingStatus.CLOSED
    existing.closed_by = user_id
    existing.closed_at = datetime.now(timezone.utc)
    existing.notes = (notes or "").strip() or None
    _write_audit(
        session,
        existing,
        "CLOSE",
        user_id,
        {
            "scope_type": SCOPE_GROUP,
            "scope_id": group.id,
            "period": normalized_period,
            "status": ClosingStatus.CLOSED.value,
            "members": len(snapshots),
            "notes": existing.notes,
        },
    )

    return GroupClosingResult(
        group_id=group.id,
        period=normalized_period,
        closing=_to_closing_record(existing),
        snapshots=snapshots,
        consolidation=consolidation,
        nci=nci,
        goodwill=goodwill,
    )


# ----------------------------------------------------------------------
# Restatement target
# ----------------------------------------------------------------------
def restatement_target(
    session: Session, scope_type: str, scope_id: UUID, closed_period: str
) -> str:
    """Return the next-period target for a correction (restatement).

    A closed or locked period is never reopened; the correction is booked in the
    following period. This helper proves that the source period really is closed
    and that the following period is still ``OPEN``, then returns its label.

    Raises:
        ValueError: When the source period is still ``OPEN`` or the target is
            not ``OPEN``.
    """
    normalized_scope = normalize_scope_type(scope_type)
    normalized_source = validate_period(closed_period)
    source_status = period_status(
        session, normalized_scope, scope_id, normalized_source
    )
    if source_status is ClosingStatus.OPEN:
        raise ValueError(
            f"Periode {normalized_source} belum ditutup; restatement hanya "
            "untuk periode CLOSED atau LOCKED."
        )

    target = next_period(normalized_source)
    target_status = period_status(session, normalized_scope, scope_id, target)
    if target_status is not ClosingStatus.OPEN:
        raise ValueError(
            f"Periode restatement {target} harus OPEN, tetapi "
            f"{target_status.value}."
        )
    return target


def restatement_plan(
    session: Session, scope_type: str, scope_id: UUID, closed_period: str
) -> RestatementPlan:
    """Return the validated ``source -> target`` pair for a correction.

    The source period must already be ``CLOSED`` or ``LOCKED`` and the following
    period must still be ``OPEN``. A journal that references this plan is a
    restatement and may not be booked anywhere else.

    Raises:
        ValueError: When the source is still open or the target is not open.
    """
    normalized_scope = normalize_scope_type(scope_type)
    normalized_source = validate_period(closed_period)
    target = restatement_target(
        session, normalized_scope, scope_id, normalized_source
    )
    return RestatementPlan(
        scope_type=normalized_scope,
        scope_id=scope_id,
        source_period=normalized_source,
        target_period=target,
    )


__all__ = [
    "ClosingRecord",
    "DOCUMENT_SOURCES",
    "DRAFT_DOCUMENT_SOURCES",
    "DRAFT_DOCUMENT_STATUSES",
    "DocumentSource",
    "GroupClosingResult",
    "KIND_DOCUMENT",
    "KIND_TRANSACTION",
    "OPEN_DOCUMENT_STATUSES",
    "OPEN_TRANSACTION_STATUSES",
    "PERIOD_PATTERN",
    "POSTING_BLOCKED",
    "PendingDocument",
    "RestatementPlan",
    "SCOPE_ENTITY",
    "SCOPE_GROUP",
    "SCOPE_TYPES",
    "SnapshotRecord",
    "TRANSACTION_SOURCES",
    "assert_can_post",
    "assert_entity_closable",
    "assert_group_closable",
    "assert_period_mutable",
    "assert_period_open",
    "check_closable",
    "check_posting_allowed",
    "close_entity_period",
    "close_group_period",
    "draft_documents",
    "get_closing",
    "group_member_ids",
    "load_snapshots",
    "lock_period",
    "member_closing_statuses",
    "next_period",
    "normalize_scope_type",
    "open_transactions",
    "pending_documents",
    "period_of_date",
    "period_status",
    "restatement_plan",
    "restatement_target",
    "save_consolidation_snapshot",
    "snapshot_balances",
    "validate_period",
]






