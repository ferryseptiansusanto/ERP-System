"""Reporting-group domain: groups, shareholders, ownership, and membership.

These four tables are the PSAK 65 / IFRS 10 control structure that consolidation
is built on:

* :class:`ReportingGroup` — a consolidation group. ``LEGAL`` groups are formal
  holdings and therefore must name a parent entity; ``MANAGERIAL`` groups are
  internal reporting views and must not.
* :class:`Shareholder` — an owner: individual, entity, foundation, government.
* :class:`Ownership` — periodic share ownership of one shareholder in one
  entity. Direct, effective, and control percentages are kept apart, and
  ``has_control`` records de-facto control even when the percentage is low.
* :class:`GroupMembership` — which entity belongs to which group, which parent
  entity holds it (``A -> B -> C`` chains), and with what percentage.

Rules encoded in the schema here: percentages are ``Numeric(6, 3)`` and
``Decimal`` only (never ``float``); a percentage lies in ``(0, 100]``; an
ownership period never ends before it starts; and an entity can never be its
own parent, which keeps the recursive traversal free of trivial cycles.

The tables are global (not company/branch scoped): a group spans companies, so
``BranchScopedMixin`` does not apply. Access to a group is decided by
``core/permissions.py``, not by a ``company_id`` column.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base, GroupType


class ReportingGroup(AuditMixin, Base):
    """A consolidation group, either a legal holding or a managerial view."""

    __tablename__ = "reporting_groups"
    __table_args__ = (
        # LEGAL groups consolidate a real holding and need a parent entity;
        # MANAGERIAL groups exist for internal reporting and have none.
        CheckConstraint(
            "(group_type = 'LEGAL' AND parent_entity_id IS NOT NULL) "
            "OR (group_type = 'MANAGERIAL' AND parent_entity_id IS NULL)",
            name="ck_reporting_group_type_parent",
        ),
    )

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    group_type: Mapped[GroupType] = mapped_column(Enum(GroupType), nullable=False)
    #: Parent legal entity of a LEGAL group; NULL for MANAGERIAL groups.
    parent_entity_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=True
    )
    #: ISO-4217 currency every member entity is translated into.
    reporting_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: Free-form consolidation settings (elimination rules, thresholds, ...).
    consolidation_policy: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # ``is_active``, ``created_at``, ``updated_at``, ``created_by_id`` come from
    # AuditMixin.
    parent_entity: Mapped[Optional["Company"]] = relationship(
        foreign_keys="ReportingGroup.parent_entity_id"
    )
    memberships: Mapped[List["GroupMembership"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class Shareholder(AuditMixin, Base):
    """A shareholder: individual, entity, foundation, government, or other."""

    __tablename__ = "shareholders"

    #: INDIVIDUAL / ENTITY / FOUNDATION / GOVERNMENT / OTHER.
    shareholder_type: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    #: NPWP, KTP, or passport number.
    identity_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    #: Set when the shareholder itself is a legal entity of this system.
    entity_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=True
    )

    entity: Mapped[Optional["Company"]] = relationship(
        foreign_keys="Shareholder.entity_id"
    )
    ownerships: Mapped[List["Ownership"]] = relationship(
        back_populates="shareholder", cascade="all, delete-orphan"
    )


class Ownership(AuditMixin, Base):
    """Share ownership of one shareholder in one entity, valid for a period."""

    __tablename__ = "ownerships"
    __table_args__ = (
        # Natural key: one ownership record per shareholder/entity/start date.
        UniqueConstraint(
            "shareholder_id",
            "entity_id",
            "effective_from",
            name="uq_ownership_shareholder_entity_period",
        ),
        CheckConstraint(
            "direct_pct > 0 AND direct_pct <= 100", name="ck_ownership_direct_pct"
        ),
        CheckConstraint(
            "effective_pct > 0 AND effective_pct <= 100",
            name="ck_ownership_effective_pct",
        ),
        CheckConstraint(
            "control_pct > 0 AND control_pct <= 100", name="ck_ownership_control_pct"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_ownership_period",
        ),
    )

    shareholder_id: Mapped[UUID] = mapped_column(
        ForeignKey("shareholders.id", ondelete="CASCADE"), nullable=False
    )
    entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: Direct shares held by this shareholder.
    direct_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    #: Effective shares after multi-level aggregation.
    effective_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    #: Control percentage, which may differ from ownership.
    control_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    #: True when the shareholder controls the entity (PSAK 65), even below 50%.
    has_control: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    #: NULL means the ownership is still in force.
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    shareholder: Mapped["Shareholder"] = relationship(back_populates="ownerships")
    entity: Mapped["Company"] = relationship(foreign_keys="Ownership.entity_id")


class GroupMembership(AuditMixin, Base):
    """Membership of one entity in a reporting group, valid for a period."""

    __tablename__ = "group_memberships"
    __table_args__ = (
        # Natural key required by 16-model-group-consolidation.md.
        UniqueConstraint(
            "group_id",
            "entity_id",
            "effective_from",
            name="uq_group_membership_group_entity_period",
        ),
        CheckConstraint(
            "ownership_pct > 0 AND ownership_pct <= 100",
            name="ck_group_membership_ownership_pct",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_group_membership_period",
        ),
        # A direct self-parent would make every recursive traversal loop.
        CheckConstraint(
            "parent_entity_id IS NULL OR parent_entity_id <> entity_id",
            name="ck_group_membership_parent_not_self",
        ),
    )

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("reporting_groups.id", ondelete="CASCADE"), nullable=False
    )
    entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: Holding entity inside the group; NULL for the group's root entity.
    parent_entity_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=True
    )
    #: Percentage of the entity owned inside this group.
    ownership_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    #: NULL means the entity is still a member.
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    group: Mapped["ReportingGroup"] = relationship(back_populates="memberships")
    entity: Mapped["Company"] = relationship(
        foreign_keys="GroupMembership.entity_id"
    )
    parent_entity: Mapped[Optional["Company"]] = relationship(
        foreign_keys="GroupMembership.parent_entity_id"
    )


__all__ = [
    "GroupMembership",
    "Ownership",
    "ReportingGroup",
    "Shareholder",
]


