"""Business logic for the Grup & Kepemilikan module (``group_ownership``).

The module owns two responsibilities the tables cannot express:

* **Struktur grup** — create/edit/delete a reporting group and its members,
  with the ``LEGAL``/``MANAGERIAL`` rule enforced *before* PostgreSQL does
  (the database check is the last line of defence, not the user message), and
  with a cross-holding check whenever an edge is added.
* **Angka turunan** — ``ownerships.effective_pct`` / ``control_pct`` /
  ``has_control`` are recalculated from :mod:`modules.group.group_service` and
  written back in one transaction. Without this action nothing would refresh
  those columns, and NCI/consolidation (Tahap 6) would read stale numbers.

Group tables carry no ``company_id``/``branch_id``, so ``AccessScope`` does not
apply here: the rows are global and access is decided by the permission
catalog (``group_ownership``) plus ``core.permissions.user_can_access_group``.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Callable, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.parsing import parse_date, parse_decimal
from model.base import GroupType
from model.company import Company
from model.group import GroupMembership, Ownership, ReportingGroup, Shareholder
from modules.group import group_service
from modules.group.group_service import OwnershipEdge, OwnershipGraph
from modules.group.group_state import (
    EntityOption,
    GroupSnapshot,
    GroupState,
    MembershipSnapshot,
)

if TYPE_CHECKING:
    from core.access_scope import AccessScope
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)

#: Values accepted by ``ReportingGroup.group_type``.
GROUP_TYPES = ("LEGAL", "MANAGERIAL")
HUNDRED = Decimal("100")
ZERO = Decimal("0.000")


class GroupLogic(BaseLogic):
    """Business logic and data access for reporting groups."""

    module_id = "group_ownership"

    def __init__(
        self,
        state: GroupState,
        on_change: Callable[[], None],
        permissions: Optional["EffectivePermissions"] = None,
        scope: Optional["AccessScope"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions, scope=scope)
        self.state.group_types = list(GROUP_TYPES)

    # ------------------------------------------------------------------
    # Public API — reads
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Reload groups, entity options, and the members of the selection."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.groups = self._load_groups(session)
                self.state.entities = self._load_entities(session)
                self._keep_selection_valid()
                self.state.members = self._load_members(
                    session, self.state.selected_group_id
                )
                self.state.selected_group_label = self._selection_label()
        except Exception:
            logger.exception("Failed to load reporting-group data")
            self.state.error_message = "Gagal memuat data grup."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Filter the group list by code or name."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def select_group(self, group_id: Optional[UUID]) -> None:
        """Show the members of ``group_id`` (``None`` clears the selection)."""
        self.state.selected_group_id = group_id
        self.state.success_message = ""
        self.state.error_message = ""
        self.refresh()

    # ------------------------------------------------------------------
    # Public API — group CRUD
    # ------------------------------------------------------------------
    def create_group(
        self,
        code: str,
        name: str,
        group_type: str,
        parent_entity_id: Optional[UUID],
        reporting_currency: str,
        is_active: bool,
    ) -> None:
        """Create a reporting group."""
        code = (code or "").strip().upper()
        name = (name or "").strip()
        currency = (reporting_currency or "").strip().upper()

        def mutate(session: Session) -> None:
            self._require("create")
            self._validate_group(
                session,
                code=code,
                name=name,
                group_type=group_type,
                parent_entity_id=parent_entity_id,
                currency=currency,
            )
            group = ReportingGroup(
                id=uuid4(),
                code=code,
                name=name,
                group_type=GroupType(group_type),
                parent_entity_id=parent_entity_id,
                reporting_currency=currency,
                is_active=is_active,
            )
            session.add(group)
            # No flush: ``get_db_session`` only commits when the session still
            # holds a pending change, and a flushed row no longer counts.
            self.state.selected_group_id = group.id

        self._mutate(mutate, f"Grup '{name}' berhasil dibuat.")

    def update_group(
        self,
        group_id: Optional[UUID],
        name: str,
        group_type: str,
        parent_entity_id: Optional[UUID],
        reporting_currency: str,
        is_active: bool,
    ) -> None:
        """Update a reporting group (the code is the stable key)."""
        name = (name or "").strip()
        currency = (reporting_currency or "").strip().upper()

        def mutate(session: Session) -> None:
            self._require("update")
            group = self._get_group(session, group_id)
            self._validate_group(
                session,
                code=group.code,
                name=name,
                group_type=group_type,
                parent_entity_id=parent_entity_id,
                currency=currency,
                group_id=group.id,
            )
            group.name = name
            group.group_type = GroupType(group_type)
            group.parent_entity_id = parent_entity_id
            group.reporting_currency = currency
            group.is_active = is_active

        self._mutate(mutate, "Data grup berhasil diperbarui.")

    def delete_group(self, group_id: Optional[UUID]) -> None:
        """Delete a group; its memberships go with it (cascade)."""

        def mutate(session: Session) -> None:
            self._require("delete")
            group = self._get_group(session, group_id)
            session.delete(group)
            self.state.selected_group_id = None

        self._mutate(mutate, "Grup berhasil dihapus.")

    # ------------------------------------------------------------------
    # Public API — members and derived percentages
    # ------------------------------------------------------------------
    def add_member(
        self,
        member_entity_id: Optional[UUID],
        parent_entity_id: Optional[UUID],
        ownership_pct: str,
        effective_from: str,
        effective_to: str = "",
    ) -> None:
        """Add an entity to the selected group with its ownership percentage."""
        pct = parse_decimal(ownership_pct, "Persentase kepemilikan")
        start = parse_date(effective_from)
        end = parse_date(effective_to, default=None) if (effective_to or "").strip() else None

        def mutate(session: Session) -> None:
            self._require("create")
            group = self._get_group(session, self.state.selected_group_id)
            self._validate_membership(
                session,
                group,
                member_entity_id=member_entity_id,
                parent_entity_id=parent_entity_id,
                pct=pct,
                effective_from=start,
                effective_to=end,
            )
            session.add(
                GroupMembership(
                    id=uuid4(),
                    group_id=group.id,
                    entity_id=member_entity_id,
                    parent_entity_id=parent_entity_id,
                    ownership_pct=pct,
                    effective_from=start,
                    effective_to=end,
                )
            )
            # The pending edge is checked in memory: flushing here would leave
            # the session with no pending change and the row would never be
            # committed by ``get_db_session``.
            pending = (
                OwnershipEdge(
                    parent_entity_id=parent_entity_id,
                    child_entity_id=member_entity_id,
                    pct=pct,
                )
                if parent_entity_id is not None
                else None
            )
            self._assert_no_cycle(session, group.id, pending)

        self._mutate(mutate, "Anggota grup berhasil ditambahkan.")

    def remove_member(self, membership_id: Optional[UUID]) -> None:
        """Remove one membership row from its group."""

        def mutate(session: Session) -> None:
            self._require("delete")
            membership = session.get(GroupMembership, membership_id)
            if membership is None:
                raise ValueError("Anggota grup tidak ditemukan.")
            session.delete(membership)

        self._mutate(mutate, "Anggota grup berhasil dihapus.")

    def recalculate_ownership(self) -> None:
        """Refresh ``effective_pct``/``control_pct``/``has_control``.

        Only the ``ownerships`` rows of this group's member entities are
        touched, in a single transaction, so a failure never leaves half of the
        register recalculated. The numbers come from
        :func:`modules.group.group_service.build_valuation`, the same engine the
        consolidation stage uses.
        """

        def mutate(session: Session) -> None:
            self._require("update")
            group = self._get_group(session, self.state.selected_group_id)
            member_ids = session.scalars(
                select(GroupMembership.entity_id).where(
                    GroupMembership.group_id == group.id,
                    GroupMembership.is_active.is_(True),
                )
            ).all()
            if not member_ids:
                raise ValueError(
                    "Grup ini belum punya anggota; tambahkan entitas terlebih dulu."
                )

            rows = session.scalars(
                select(Ownership).where(
                    Ownership.entity_id.in_(member_ids),
                    Ownership.is_active.is_(True),
                )
            ).all()
            if not rows:
                raise ValueError(
                    "Belum ada data kepemilikan (ownership) untuk entitas grup "
                    "ini. Isi kepemilikan pemegang saham terlebih dulu."
                )

            holder_entities = {
                shareholder_id: entity_id
                for shareholder_id, entity_id in session.execute(
                    select(Shareholder.id, Shareholder.entity_id).where(
                        Shareholder.id.in_({row.shareholder_id for row in rows})
                    )
                ).all()
            }
            graph = group_service.load_shareholder_graph(session)

            updated = 0
            for row in rows:
                valuation = group_service.build_valuation(
                    row, holder_entities.get(row.shareholder_id), graph, row.entity_id
                )
                if (
                    row.effective_pct == valuation.effective_pct
                    and row.control_pct == valuation.control_pct
                    and bool(row.has_control) == valuation.has_control
                ):
                    continue
                row.effective_pct = valuation.effective_pct
                row.control_pct = valuation.control_pct
                row.has_control = valuation.has_control
                updated += 1
            self.state.updated_rows = updated

        self._mutate(mutate, "Perhitungan kepemilikan selesai.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_groups(self, session: Session) -> List[GroupSnapshot]:
        """Group rows with the parent entity label and the member count."""
        stmt = (
            select(ReportingGroup, Company, func.count(GroupMembership.id))
            .outerjoin(Company, Company.id == ReportingGroup.parent_entity_id)
            .outerjoin(GroupMembership, GroupMembership.group_id == ReportingGroup.id)
            .group_by(ReportingGroup.id, Company.id)
            .order_by(ReportingGroup.code)
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            stmt = stmt.where(
                or_(ReportingGroup.code.ilike(like), ReportingGroup.name.ilike(like))
            )
        return [
            GroupSnapshot(
                id=group.id,
                code=group.code,
                name=group.name,
                group_type=group.group_type.value,
                parent_entity_id=group.parent_entity_id,
                parent_entity_label=(
                    f"{parent.code} — {parent.name}" if parent is not None else "-"
                ),
                reporting_currency=group.reporting_currency,
                member_count=member_count,
                is_active=group.is_active,
            )
            for group, parent, member_count in session.execute(stmt).all()
        ]

    def _load_entities(self, session: Session) -> List[EntityOption]:
        """Active companies, used by the parent/member dropdowns."""
        stmt = (
            select(Company)
            .where(Company.is_active.is_(True))
            .order_by(Company.code)
        )
        return [
            EntityOption(id=company.id, label=f"{company.code} — {company.name}")
            for company in session.scalars(stmt).all()
        ]

    def _load_members(
        self, session: Session, group_id: Optional[UUID]
    ) -> List[MembershipSnapshot]:
        """Members of one group with their aggregated effective stake."""
        if group_id is None:
            return []
        members = session.scalars(
            select(GroupMembership)
            .where(
                GroupMembership.group_id == group_id,
                GroupMembership.is_active.is_(True),
            )
            .order_by(GroupMembership.effective_from)
        ).all()
        if not members:
            return []

        graph = group_service.load_membership_graph(session, group_id)
        roots = graph.roots()
        labels = self._entity_labels(
            session,
            {member.entity_id for member in members}
            | {
                member.parent_entity_id
                for member in members
                if member.parent_entity_id is not None
            },
        )

        snapshots: List[MembershipSnapshot] = []
        for member in members:
            effective, controlled = self._member_stake(graph, roots, member)
            snapshots.append(
                MembershipSnapshot(
                    id=member.id,
                    entity_id=member.entity_id,
                    entity_label=labels.get(member.entity_id, str(member.entity_id)),
                    parent_entity_label=(
                        labels.get(member.parent_entity_id, str(member.parent_entity_id))
                        if member.parent_entity_id is not None
                        else "-"
                    ),
                    ownership_pct=member.ownership_pct,
                    effective_pct=effective,
                    has_control=controlled,
                    effective_from=member.effective_from,
                    effective_to=member.effective_to,
                )
            )
        return snapshots

    def _member_stake(self, graph, roots, member: GroupMembership):
        """Return ``(effective_pct, has_control)`` for one member row.

        A root member (no parent inside the group) is the starting point of its
        own chain, so it counts as fully held by the group. A cross-holding is
        reported through ``error_message`` instead of silently showing 0 %.
        """
        if member.parent_entity_id is None:
            return HUNDRED, True
        try:
            effective = sum(
                (graph.effective_pct(root, member.entity_id) for root in roots),
                ZERO,
            )
            controlled = any(
                graph.has_control(root, member.entity_id) for root in roots
            )
        except ValueError as exc:
            self.state.error_message = str(exc)
            return ZERO, False
        return group_service.quantize_pct(effective), controlled

    def _entity_labels(self, session: Session, ids) -> dict:
        """Map company ids to ``"CODE — Name"`` labels."""
        if not ids:
            return {}
        rows = session.execute(
            select(Company.id, Company.code, Company.name).where(Company.id.in_(ids))
        ).all()
        return {row.id: f"{row.code} — {row.name}" for row in rows}

    def _keep_selection_valid(self) -> None:
        """Drop a stale selection and default to the first group."""
        ids = {group.id for group in self.state.groups}
        if self.state.selected_group_id not in ids:
            self.state.selected_group_id = self.state.groups[0].id if ids else None

    def _selection_label(self) -> str:
        """``"CODE — Name"`` of the selected group, empty when nothing matches."""
        for group in self.state.groups:
            if group.id == self.state.selected_group_id:
                return f"{group.code} — {group.name}"
        return ""

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _get_group(
        self, session: Session, group_id: Optional[UUID]
    ) -> ReportingGroup:
        if group_id is None:
            raise ValueError("Pilih grup terlebih dahulu.")
        group = session.get(ReportingGroup, group_id)
        if group is None:
            raise ValueError("Grup tidak ditemukan.")
        return group

    def _require_entity(
        self, session: Session, target_entity_id: Optional[UUID], label: str
    ) -> Company:
        """Return the company or raise a user-facing ``ValueError``."""
        if target_entity_id is None:
            raise ValueError(f"{label} wajib dipilih.")
        company = session.get(Company, target_entity_id)
        if company is None:
            raise ValueError(f"{label} tidak ditemukan.")
        if not company.is_active:
            raise ValueError(f"{label} tidak aktif.")
        return company

    def _validate_group(
        self,
        session: Session,
        *,
        code: str,
        name: str,
        group_type: str,
        parent_entity_id: Optional[UUID],
        currency: str,
        group_id: Optional[UUID] = None,
    ) -> None:
        """Enforce the ``16-model-group-consolidation.md`` rules up front."""
        if not code or not name:
            raise ValueError("Kode dan nama grup wajib diisi.")
        if group_type not in GROUP_TYPES:
            raise ValueError("Tipe grup harus LEGAL atau MANAGERIAL.")
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError(
                "Mata uang pelaporan harus 3 huruf sesuai ISO 4217 (mis. IDR)."
            )
        if group_type == "LEGAL" and parent_entity_id is None:
            raise ValueError("Grup LEGAL wajib punya entitas induk.")
        if group_type == "MANAGERIAL" and parent_entity_id is not None:
            raise ValueError("Grup MANAGERIAL tidak boleh punya entitas induk.")
        if parent_entity_id is not None:
            self._require_entity(session, parent_entity_id, "Entitas induk")

        duplicate = select(ReportingGroup.id).where(ReportingGroup.code == code)
        if group_id is not None:
            duplicate = duplicate.where(ReportingGroup.id != group_id)
        if session.scalars(duplicate).first() is not None:
            raise ValueError(f"Kode grup '{code}' sudah digunakan.")

    def _validate_membership(
        self,
        session: Session,
        group: ReportingGroup,
        *,
        member_entity_id: Optional[UUID],
        parent_entity_id: Optional[UUID],
        pct: Decimal,
        effective_from: date,
        effective_to: Optional[date],
    ) -> None:
        """Validate one membership edge before it is written."""
        self._require_entity(session, member_entity_id, "Entitas anggota")
        if pct <= ZERO or pct > HUNDRED:
            raise ValueError(
                "Persentase kepemilikan harus lebih dari 0 dan maksimal 100."
            )
        if effective_to is not None and effective_to < effective_from:
            raise ValueError(
                "Tanggal berakhir tidak boleh sebelum tanggal mulai berlaku."
            )

        if parent_entity_id is not None:
            if parent_entity_id == member_entity_id:
                raise ValueError("Entitas tidak boleh menjadi induk dirinya sendiri.")
            self._require_entity(session, parent_entity_id, "Entitas induk")
            member_ids = set(
                session.scalars(
                    select(GroupMembership.entity_id).where(
                        GroupMembership.group_id == group.id
                    )
                ).all()
            )
            parent_known = (
                parent_entity_id in member_ids
                or parent_entity_id == group.parent_entity_id
            )
            if not parent_known:
                raise ValueError("Entitas induk harus sudah menjadi anggota grup ini.")

        duplicate = select(GroupMembership.id).where(
            GroupMembership.group_id == group.id,
            GroupMembership.entity_id == member_entity_id,
            GroupMembership.effective_from == effective_from,
        )
        if session.scalars(duplicate).first() is not None:
            raise ValueError(
                "Entitas ini sudah terdaftar di grup pada tanggal tersebut."
            )

    def _assert_no_cycle(
        self,
        session: Session,
        group_id: UUID,
        pending: Optional[OwnershipEdge] = None,
    ) -> None:
        """Refuse an edge that closes a cross-holding.

        ``pending`` is the edge the caller is about to insert. It is merged into
        the persisted graph in memory, so the check runs before the INSERT and
        without flushing the pending row (a flush would defeat
        ``get_db_session``'s commit-on-change rule).
        """
        graph = group_service.load_membership_graph(session, group_id)
        if pending is not None:
            graph = OwnershipGraph.from_edges(graph.edges + (pending,))
        cycles = graph.cycles()
        if not cycles:
            return
        rendered = "; ".join(
            " -> ".join(str(node) for node in cycle) for cycle in cycles[:3]
        )
        raise ValueError(f"Struktur grup membentuk siklus kepemilikan: {rendered}")

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            # Mode grup (konsolidasi) bersifat read-only untuk semua penulisan.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Group operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Group operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during group operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()





