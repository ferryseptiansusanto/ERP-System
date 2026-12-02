"""UI state for the reporting-group module (Grup & Kepemilikan).

Plain dataclasses only: no Flet and no SQLAlchemy imports, so the state can be
built in a test without a page or a session (``10-architecture.md``). Every ORM
row leaves the logic layer as one of these snapshots — a detached instance in
state would explode on the first attribute access after the session closes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID


@dataclass
class GroupSnapshot:
    """One reporting group with its parent entity and member count."""

    id: UUID
    code: str
    name: str
    group_type: str
    parent_entity_id: Optional[UUID]
    parent_entity_label: str
    reporting_currency: str
    member_count: int
    is_active: bool


@dataclass
class MembershipSnapshot:
    """One member entity of a group, with its calculated stake."""

    id: UUID
    entity_id: UUID
    entity_label: str
    parent_entity_label: str
    ownership_pct: Decimal
    effective_pct: Decimal
    has_control: bool
    effective_from: date
    effective_to: Optional[date]


@dataclass
class EntityOption:
    """A company that can be a parent or a member of a group."""

    id: UUID
    label: str


@dataclass
class GroupState:
    """In-memory state for the Grup & Kepemilikan module."""

    groups: List[GroupSnapshot] = field(default_factory=list)
    members: List[MembershipSnapshot] = field(default_factory=list)
    entities: List[EntityOption] = field(default_factory=list)
    group_types: List[str] = field(default_factory=list)
    selected_group_id: Optional[UUID] = None
    selected_group_label: str = ""
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
    #: Rows whose derived percentages changed in the last recalculation.
    updated_rows: int = 0
