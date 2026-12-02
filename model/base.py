"""Shared SQLAlchemy primitives: declarative base, mixins, and every enum.

This module is the single home for the primitives that more than one domain
module needs. It must never import another ``model.*`` module: domain files
depend on ``base``, never the other way around, which keeps the package free of
circular imports.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column


# ==============================================================================
# BASE & MIXINS
# ==============================================================================


class Base(DeclarativeBase):
    """Base class utama untuk seluruh model SQLAlchemy."""

    pass


class AuditMixin:
    """Mixin standar untuk mencatat waktu dan status aktif setiap record."""

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    created_by_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True),
        nullable=True,
    )


class BranchScopedMixin:
    """Company/branch ownership for operational records.

    Every operational document carries both ids so query scoping never needs a
    join and so a branch id can never point at another company. The composite
    foreign key ``(branch_id, company_id) -> branches(id, company_id)``
    enforces that pairing while still allowing NULL for legacy rows.
    """

    company_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    branch_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True, index=True
    )

    @declared_attr.directive
    def __table_args__(cls) -> tuple:
        # A fresh constraint object per subclass; sharing one instance raises
        # "This ForeignKey already has a parent".
        return (
            ForeignKeyConstraint(
                ["branch_id", "company_id"],
                ["branches.id", "branches.company_id"],
                name="fk_branch_scoped_branch_company",
            ),
        )


# ==============================================================================
# ENUMS (Standarisasi Status & Tipe Dokumen)
# ==============================================================================


class DocumentStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    PARTIAL = "PARTIAL"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class AccountType(str, enum.Enum):
    ASSET = "ASSET"  # Aset (Kas, Bank, Piutang, Persediaan)
    LIABILITY = "LIABILITY"  # Kewajiban / Utang
    EQUITY = "EQUITY"  # Modal
    REVENUE = "REVENUE"  # Pendapatan
    EXPENSE = "EXPENSE"  # Beban & HPP


class StockMoveType(str, enum.Enum):
    IN = "IN"  # Barang Masuk (Pembelian / Retur Jual)
    OUT = "OUT"  # Barang Keluar (Penjualan / Retur Beli)
    TRANSFER = "TRANSFER"  # Mutasi Antar Gudang
    ADJUSTMENT = "ADJUSTMENT"  # Stock Opname / Penyesuaian


class InvoiceType(str, enum.Enum):
    CUSTOMER_INVOICE = "CUSTOMER_INVOICE"  # Piutang (AR)
    VENDOR_BILL = "VENDOR_BILL"  # Utang (AP)


class PermissionEffect(str, enum.Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"


class LegalForm(str, enum.Enum):
    """Badan hukum entitas (dipakai pada profil grup/perusahaan)."""

    PT = "PT"
    CV = "CV"
    KOPERASI = "KOPERASI"
    YAYASAN = "YAYASAN"
    PERUM = "PERUM"
    PO = "PO"
    FIRMA = "FIRMA"
    LAINNYA = "LAINNYA"


class GroupType(str, enum.Enum):
    """Jenis grup pelaporan.

    ``LEGAL`` = holding formal, wajib punya entitas induk.
    ``MANAGERIAL`` = grup manajerial untuk pelaporan internal, tanpa induk.
    """

    LEGAL = "LEGAL"
    MANAGERIAL = "MANAGERIAL"


class TranslationType(str, enum.Enum):
    """Exchange-rate family used when translating an entity's statements.

    ``CLOSING`` translates the balance sheet (rate at period end),
    ``AVERAGE`` translates profit and loss, and ``HISTORICAL`` translates
    equity. See ``.cline/rules/21-multi-currency.md``.
    """

    CLOSING = "CLOSING"
    AVERAGE = "AVERAGE"
    HISTORICAL = "HISTORICAL"


class ClosingStatus(str, enum.Enum):
    """Lifecycle of an accounting period (``.cline/rules/23-period-closing.md``).

    ``OPEN`` accepts ordinary postings, ``CLOSED`` accepts only adjustment
    journals, and ``LOCKED`` is immutable — a correction after closing is made
    in the following period instead.
    """

    OPEN = "OPEN"
    CLOSED = "CLOSED"
    LOCKED = "LOCKED"


__all__ = [
    "AccountType",
    "AuditMixin",
    "Base",
    "BranchScopedMixin",
    "ClosingStatus",
    "DocumentStatus",
    "GroupType",
    "InvoiceType",
    "LegalForm",
    "PermissionEffect",
    "StockMoveType",
    "TranslationType",
]
