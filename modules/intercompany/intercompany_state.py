"""UI state for the intercompany reconciliation module (``group_intercompany``).

Plain dataclasses only: no Flet and no SQLAlchemy imports, so the state can be
built in a test without a page or a session (``10-architecture.md``). Every ORM
row leaves the logic layer as one of these snapshots — a detached instance in
state would explode on the first attribute access after the session closes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

#: Local mirror of the money quantum; keeps the state free of service imports.
ZERO = Decimal("0.0000")


@dataclass
class GroupOption:
    """A reporting group the user may reconcile."""

    id: UUID
    label: str
    reporting_currency: str


@dataclass
class EntityOption:
    """A company that can take part in an intercompany transaction."""

    id: UUID
    label: str
    currency_code: str


@dataclass
class DocTypeOption:
    """A selectable intercompany document type."""

    value: str
    label: str


@dataclass
class TransactionSnapshot:
    """One intercompany transaction row rendered by the view."""

    id: UUID
    transaction_date: date
    doc_type: str
    doc_type_label: str
    doc_number: str
    from_label: str
    to_label: str
    amount: Decimal
    currency: str
    amount_in_group_ccy: Decimal
    is_eliminated: bool
    eliminated_at: Optional[datetime]


@dataclass
class ReconciliationSnapshot:
    """Both legs of one entity pair and their difference."""

    pair_label: str
    first_to_second: Decimal
    second_to_first: Decimal
    difference: Decimal
    is_reconciled: bool
    transaction_count: int


@dataclass
class IntercompanyState:
    """In-memory state for the intercompany reconciliation module."""

    groups: List[GroupOption] = field(default_factory=list)
    entities: List[EntityOption] = field(default_factory=list)
    transactions: List[TransactionSnapshot] = field(default_factory=list)
    reconciliations: List[ReconciliationSnapshot] = field(default_factory=list)
    doc_types: List[DocTypeOption] = field(default_factory=list)
    selected_group_id: Optional[UUID] = None
    selected_group_label: str = ""
    reporting_currency: str = ""
    #: ``YYYY-MM-DD``; empty means "all dates".
    as_of_date: str = ""
    is_reconciled: bool = True
    difference_total: Decimal = ZERO
    open_count: int = 0
    #: Rows flagged by the last elimination run.
    eliminated_rows: int = 0
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
