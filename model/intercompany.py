"""Intercompany domain: account mapping and paired transactions.

Every transaction between two entities of the same group must be identifiable
and reconcilable before consolidation (``22-intercompany.md``):

* :class:`IntercompanyAccount` maps the receivable account of one entity to the
  payable account of the other, so an elimination can be posted without guessing
  which accounts offset each other.
* :class:`IntercompanyTransaction` records one side of such a transaction, with
  both entities (``from_entity_id`` / ``to_entity_id``), the transaction currency
  and amount, and ``amount_in_group_ccy`` — the same amount translated into the
  group's reporting currency at the transaction date.

Amounts are ``Numeric(18, 4)`` and :class:`~decimal.Decimal`; ``float`` is never
used. Both tables are global (a group spans companies), so
``BranchScopedMixin`` does not apply and access is decided by the permission
catalog plus group membership.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base


class IntercompanyAccount(AuditMixin, Base):
    """Account mapping between two entities of one reporting group."""

    __tablename__ = "intercompany_accounts"
    __table_args__ = (
        # One mapping per direction and source account.
        UniqueConstraint(
            "group_id",
            "from_entity_id",
            "to_entity_id",
            "from_account_id",
            name="uq_intercompany_account_mapping",
        ),
        CheckConstraint(
            "from_entity_id <> to_entity_id",
            name="ck_intercompany_account_entity_pair",
        ),
    )

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("reporting_groups.id", ondelete="CASCADE"), nullable=False
    )
    from_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    to_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    #: Account held by ``from_entity_id`` (e.g. its intercompany receivable).
    from_account_id: Mapped[UUID] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    #: Matching account held by ``to_entity_id`` (e.g. its intercompany payable).
    to_account_id: Mapped[UUID] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=False
    )

    group: Mapped["ReportingGroup"] = relationship()
    from_entity: Mapped["Company"] = relationship(
        foreign_keys="IntercompanyAccount.from_entity_id"
    )
    to_entity: Mapped["Company"] = relationship(
        foreign_keys="IntercompanyAccount.to_entity_id"
    )
    from_account: Mapped["ChartOfAccounts"] = relationship(
        foreign_keys="IntercompanyAccount.from_account_id"
    )
    to_account: Mapped["ChartOfAccounts"] = relationship(
        foreign_keys="IntercompanyAccount.to_account_id"
    )


class IntercompanyTransaction(AuditMixin, Base):
    """One side of a transaction between two entities of the same group."""

    __tablename__ = "intercompany_transactions"
    __table_args__ = (
        CheckConstraint(
            "from_entity_id <> to_entity_id",
            name="ck_intercompany_transaction_entity_pair",
        ),
        CheckConstraint(
            "amount > 0", name="ck_intercompany_transaction_positive_amount"
        ),
        Index(
            "ix_intercompany_transaction_group_date",
            "group_id",
            "transaction_date",
        ),
    )

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("reporting_groups.id", ondelete="CASCADE"), nullable=False
    )
    from_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    to_entity_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: INVOICE / PO / JOURNAL / LOAN / DIVIDEND.
    doc_type: Mapped[str] = mapped_column(String(30), nullable=False)
    doc_number: Mapped[str] = mapped_column(String(50), nullable=False)
    #: Amount in ``currency`` (the transaction currency).
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: ``amount`` translated into the group's reporting currency.
    amount_in_group_ccy: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )
    is_eliminated: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    eliminated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    group: Mapped["ReportingGroup"] = relationship()
    from_entity: Mapped["Company"] = relationship(
        foreign_keys="IntercompanyTransaction.from_entity_id"
    )
    to_entity: Mapped["Company"] = relationship(
        foreign_keys="IntercompanyTransaction.to_entity_id"
    )


__all__ = ["IntercompanyAccount", "IntercompanyTransaction"]

