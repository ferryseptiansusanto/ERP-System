from __future__ import annotations

import enum
from datetime import datetime, date
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# ==============================================================================
# BASE & MIXINS (Dapat dipindahkan ke core/base_model.py jika diinginkan)
# ==============================================================================


class Base(DeclarativeBase):
    """Base class utama untuk seluruh model SQLAlchemy."""

    pass


class AuditMixin:
    """Mixin standar untuk mencatat waktu dan status aktif setiap record."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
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
    created_by_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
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


# ==============================================================================
# 1. CORE & AUTH MODULES (User, Role, Permission, Sequence, Audit Log)
# ==============================================================================


class Role(AuditMixin, Base):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    users: Mapped[List["User"]] = relationship(back_populates="role")
    permissions: Mapped[List["RolePermission"]] = relationship(
        back_populates="role", cascade="all, delete-orphan"
    )


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )  # e.g. 'sales.approve'
    module_name: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    roles: Mapped[List["RolePermission"]] = relationship(back_populates="permission")


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    permission_id: Mapped[int] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )

    role: Mapped["Role"] = relationship(back_populates="permissions")
    permission: Mapped["Permission"] = relationship(back_populates="roles")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(
        String(120), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    role_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    role: Mapped[Optional["Role"]] = relationship(back_populates="users")


class DocumentSequence(Base):
    """Generator penomoran dokumen otomatis (SO, PO, INV, GRN, dll)."""

    __tablename__ = "document_sequences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_type: Mapped[str] = mapped_column(
        String(30), unique=True, nullable=False
    )  # e.g. 'SO', 'PO', 'INV'
    prefix: Mapped[str] = mapped_column(String(20), nullable=False)  # e.g. 'SO/2026/'
    next_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    padding: Mapped[int] = mapped_column(Integer, default=5, nullable=False)


class AuditLog(Base):
    """Jejak audit perubahan data kritis."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    record_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    action: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # CREATE, UPDATE, DELETE, APPROVE
    old_values: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # JSON string
    new_values: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # JSON string
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ==============================================================================
# 2. MASTER DATA MODULE (Company/Branch, Partner, UoM, Product, Warehouse)
# ==============================================================================


class Company(AuditMixin, Base):
    __tablename__ = "companies"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    tax_id: Mapped[Optional[str]] = mapped_column(
        String(30), unique=True, nullable=True
    )  # NPWP
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    currency_code: Mapped[str] = mapped_column(
        String(10), default="IDR", nullable=False
    )

    warehouses: Mapped[List["Warehouse"]] = relationship(back_populates="company")


class Partner(AuditMixin, Base):
    """Menyatukan data Customer dan Vendor dalam satu tabel terpusat."""

    __tablename__ = "partners"

    code: Mapped[str] = mapped_column(
        String(30), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_vendor: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tax_id: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True
    )  # NPWP Partner
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payment_term_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    credit_limit: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )


class UnitOfMeasure(AuditMixin, Base):
    __tablename__ = "uoms"

    code: Mapped[str] = mapped_column(
        String(20), unique=True, nullable=False
    )  # PCS, BOX, KG
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    ratio_to_base: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("1.000000"), nullable=False
    )


class ProductCategory(AuditMixin, Base):
    __tablename__ = "product_categories"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=True
    )

    # Integrasi otomatis akun akuntansi per kategori produk
    inventory_account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    cogs_account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    revenue_account_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )

    parent: Mapped[Optional["ProductCategory"]] = relationship(
        remote_side="ProductCategory.id", back_populates="children"
    )
    children: Mapped[List["ProductCategory"]] = relationship(back_populates="parent")
    products: Mapped[List["Product"]] = relationship(back_populates="category")


class Product(AuditMixin, Base):
    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(
        String(