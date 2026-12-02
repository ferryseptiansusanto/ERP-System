"""Accounting domain: chart of accounts, journal entries, and their lines."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AccountType, AuditMixin, Base, BranchScopedMixin, DocumentStatus


class ChartOfAccounts(AuditMixin, Base):
    __tablename__ = "chart_of_accounts"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_coa_company_code"),
    )

    company_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=True
    )  # NULL denotes a shared template account.
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_type: Mapped[AccountType] = mapped_column(
        Enum(AccountType), nullable=False
    )
    parent_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )

    parent: Mapped[Optional["ChartOfAccounts"]] = relationship(
        remote_side="ChartOfAccounts.id", back_populates="children"
    )
    children: Mapped[List["ChartOfAccounts"]] = relationship(back_populates="parent")


class JournalEntry(AuditMixin, BranchScopedMixin, Base):
    """Journal entry header (jurnal umum).

    ``is_adjustment`` marks a correction journal; ``source_period`` links a
    restatement to the closed/locked period it corrects. A restatement is always
    an adjustment, hence the guard that ``source_period`` cannot be set on an
    ordinary journal.
    """

    __tablename__ = "journal_entries"
    __table_args__ = (
        # ``BranchScopedMixin`` supplies this constraint through a declared
        # attribute; declaring ``__table_args__`` here replaces it, so the
        # composite key is written out again (same name as the baseline DDL).
        ForeignKeyConstraint(
            ["branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_branch_scoped_branch_company",
        ),
        CheckConstraint(
            "source_period IS NULL OR is_adjustment",
            name="ck_journal_entry_source_period_adjustment",
        ),
        CheckConstraint(
            "source_period IS NULL OR "
            "source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
            name="ck_journal_entry_source_period_format",
        ),
    )

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: True when the entry corrects an already closed period.
    is_adjustment: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    #: Closed/locked period this restatement corrects (``YYYY-MM``).
    source_period: Mapped[Optional[str]] = mapped_column(
        String(7), nullable=True
    )

    lines: Mapped[List["JournalEntryLine"]] = relationship(
        back_populates="journal_entry", cascade="all, delete-orphan"
    )


class JournalEntryLine(Base):
    __tablename__ = "journal_entry_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    journal_entry_id: Mapped[UUID] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    debit: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    credit: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    journal_entry: Mapped["JournalEntry"] = relationship(back_populates="lines")
    account: Mapped["ChartOfAccounts"] = relationship()


__all__ = [
    "ChartOfAccounts",
    "JournalEntry",
    "JournalEntryLine",
]
