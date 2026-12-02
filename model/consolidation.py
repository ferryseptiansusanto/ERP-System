"""Consolidation domain: closing, snapshots, rates, acquisitions, goodwill, NCI.

The module owns the tables of ``16-model-group-consolidation.md``:

* :class:`PeriodClosing` — the ``OPEN`` / ``CLOSED`` / ``LOCKED`` state of one
  period for an entity **or** for a group (``23-period-closing.md``).
* :class:`ConsolidationSnapshot` — ownership and translated balances frozen
  when a group closes. The JSON payload stores money as decimal strings
  (``"1234.0000"``), never as ``float``.
* :class:`ExchangeRate` — one dated rate per currency pair and translation
  purpose (``CLOSING`` / ``AVERAGE`` / ``HISTORICAL``).
* :class:`Acquisition` / :class:`Goodwill` — acquisition facts and goodwill,
  which only exists at consolidation level (PSAK 65).
* :class:`NciCalculation` — the non-controlling interest share of a member's
  profit and equity.

Money is ``Numeric(18, 4)`` and percentages are ``Numeric(6, 3)`` with
``Decimal`` in Python; ``float`` never appears. The tables are global reference
data, so ``BranchScopedMixin`` does not apply: access is decided by the group
permission catalog plus ``core.permissions``.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base, ClosingStatus, TranslationType


class PeriodClosing(AuditMixin, Base):
    """Closing status of one period for an entity (``ENTITY``) or group (``GROUP``).

    ``scope_id`` holds the entity id when ``scope_type`` is ``ENTITY`` and the
    reporting-group id when it is ``GROUP``. The natural key
    ``(scope_type, scope_id, period)`` keeps one authoritative status per period,
    so a second close can never create a competing row.
    """

    __tablename__ = "period_closings"
    __table_args__ = (
        UniqueConstraint(
            "scope_type",
            "scope_id",
            "period",
            name="uq_period_closing_scope_period",
        ),
        CheckConstraint(
            "scope_type IN ('ENTITY', 'GROUP')",
            name="ck_period_closing_scope_type",
        ),
        CheckConstraint(
            "period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
            name="ck_period_closing_period_format",
        ),
    )

    #: ENTITY or GROUP.
    scope_type: Mapped[str] = mapped_column(String(10), nullable=False)
    #: Entity id for ENTITY scope, reporting-group id for GROUP scope.
    scope_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, index=True
    )
    #: Accounting period in ``YYYY-MM`` form.
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    #: OPEN / CLOSED / LOCKED.
    status: Mapped[ClosingStatus] = mapped_column(
        Enum(ClosingStatus), default=ClosingStatus.OPEN, nullable=False
    )
    #: User who closed the period (NULL for a system/automated closing).
    closed_by: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: Moment the period reached ``CLOSED``.
    closed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    closed_by_user: Mapped[Optional["User"]] = relationship(
        foreign_keys="PeriodClosing.closed_by"
    )


class ConsolidationSnapshot(AuditMixin, Base):
    """Ownership and translated balances frozen when a group period closes.

    ``balances`` maps an account code to its amount in the group's reporting
    currency. Amounts are stored as strings (``"1234.0000"``) so the JSON column
    preserves the exact ``Decimal`` value instead of degrading it to ``float``.
    """

    __tablename__ = "consolidation_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "period",
            "entity_id",
            name="uq_consolidation_snapshot_group_period_entity",
        ),
        CheckConstraint(
            "effective_pct > 0 AND effective_pct <= 100",
            name="ck_consolidation_snapshot_effective_pct",
        ),
    )

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("reporting_groups.id", ondelete="CASCADE"), nullable=False
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: Effective ownership of the group in this entity at closing time.
    effective_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    #: ``{account_code: amount_in_group_currency}`` with decimal strings.
    balances: Mapped[dict] = mapped_column(JSON, nullable=False)

    group: Mapped["ReportingGroup"] = relationship(
        foreign_keys="ConsolidationSnapshot.group_id"
    )
    entity: Mapped["Company"] = relationship(
        foreign_keys="ConsolidationSnapshot.entity_id"
    )


class Acquisition(AuditMixin, Base):
    """One acquisition, the input of the goodwill calculation (PSAK 65)."""

    __tablename__ = "acquisitions"
    __table_args__ = (
        UniqueConstraint(
            "acquirer_entity_id",
            "acquired_entity_id",
            "acquisition_date",
            name="uq_acquisition_acquirer_acquired_date",
        ),
        CheckConstraint(
            "acquirer_entity_id <> acquired_entity_id",
            name="ck_acquisition_entity_pair",
        ),
        CheckConstraint(
            "ownership_pct > 0 AND ownership_pct <= 100",
            name="ck_acquisition_ownership_pct",
        ),
        CheckConstraint(
            "purchase_price >= 0", name="ck_acquisition_purchase_price"
        ),
        CheckConstraint(
            "net_assets_fair_value >= 0",
            name="ck_acquisition_net_assets_fair_value",
        ),
    )

    acquirer_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    acquired_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    net_assets_fair_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    ownership_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)

    acquirer: Mapped["Company"] = relationship(
        foreign_keys="Acquisition.acquirer_entity_id"
    )
    acquired: Mapped["Company"] = relationship(
        foreign_keys="Acquisition.acquired_entity_id"
    )


class Goodwill(AuditMixin, Base):
    """Goodwill from an acquisition — only ever at consolidation level."""

    __tablename__ = "goodwills"
    __table_args__ = (
        UniqueConstraint(
            "acquisition_id",
            "group_id",
            name="uq_goodwill_acquisition_group",
        ),
        CheckConstraint(
            "initial_amount >= 0", name="ck_goodwill_initial_amount"
        ),
        CheckConstraint(
            "accumulated_impairment >= 0",
            name="ck_goodwill_accumulated_impairment",
        ),
        CheckConstraint(
            "accumulated_impairment <= initial_amount",
            name="ck_goodwill_impairment_within_initial",
        ),
    )

    acquisition_id: Mapped[UUID] = mapped_column(
        ForeignKey("acquisitions.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("reporting_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    initial_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    accumulated_impairment: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )

    acquisition: Mapped["Acquisition"] = relationship(
        foreign_keys="Goodwill.acquisition_id"
    )
    group: Mapped["ReportingGroup"] = relationship(
        foreign_keys="Goodwill.group_id"
    )


class NciCalculation(AuditMixin, Base):
    """Non-controlling interest share of a member's profit and equity."""

    __tablename__ = "nci_calculations"
    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "entity_id",
            "period",
            name="uq_nci_calculation_group_entity_period",
        ),
        CheckConstraint(
            "nci_pct >= 0 AND nci_pct <= 100",
            name="ck_nci_calculation_pct",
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
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    #: ``100 - effective_pct`` for the entity.
    nci_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    nci_profit_share: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    nci_equity_share: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )

    group: Mapped["ReportingGroup"] = relationship(
        foreign_keys="NciCalculation.group_id"
    )
    entity: Mapped["Company"] = relationship(
        foreign_keys="NciCalculation.entity_id"
    )


class ExchangeRate(AuditMixin, Base):
    """One dated exchange rate for a currency pair and a translation purpose."""

    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint(
            "from_currency",
            "to_currency",
            "rate_date",
            "rate_type",
            name="uq_exchange_rate_pair_date_type",
        ),
        # An identity rate is never stored: the service returns 1 for it.
        CheckConstraint(
            "from_currency <> to_currency", name="ck_exchange_rate_currency_pair"
        ),
        CheckConstraint("rate > 0", name="ck_exchange_rate_positive"),
    )

    #: ISO-4217 code of the currency being translated *from*.
    from_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: ISO-4217 code of the currency being translated *to*.
    to_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: Amount of ``to_currency`` per one unit of ``from_currency``.
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    #: Date the rate belongs to (period end for closing/average rates).
    rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: CLOSING / AVERAGE / HISTORICAL.
    rate_type: Mapped[TranslationType] = mapped_column(
        Enum(TranslationType), nullable=False
    )


__all__ = [
    "Acquisition",
    "ConsolidationSnapshot",
    "ExchangeRate",
    "Goodwill",
    "NciCalculation",
    "PeriodClosing",
]
