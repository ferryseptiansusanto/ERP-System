"""Master data domain: warehouses, partners, UoM, categories, and products.

Master data is company level (not branch scoped) except for ``Warehouse``, which
carries ``(branch_id, company_id)`` so stock can be filtered per branch.
"""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from sqlalchemy import (
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base


class Warehouse(AuditMixin, Base):
    __tablename__ = "warehouses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_warehouse_branch_company",
        ),
    )

    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    company_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    branch_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )

    company: Mapped["Company"] = relationship(
        back_populates="warehouses", foreign_keys="Warehouse.company_id"
    )
    branch: Mapped[Optional["Branch"]] = relationship(
        back_populates="warehouses",
        foreign_keys="[Warehouse.branch_id, Warehouse.company_id]",
        viewonly=True,
    )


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

    products: Mapped[List["Product"]] = relationship(back_populates="uom")


class ProductCategory(AuditMixin, Base):
    __tablename__ = "product_categories"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    parent_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=True
    )

    # Integrasi otomatis akun akuntansi per kategori produk
    inventory_account_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    cogs_account_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    revenue_account_id: Mapped[Optional[UUID]] = mapped_column(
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
        String(50), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=True
    )
    uom_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("uoms.id", ondelete="RESTRICT"), nullable=True
    )
    is_sellable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_purchasable: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    standard_cost: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
    sale_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )

    category: Mapped[Optional["ProductCategory"]] = relationship(
        back_populates="products"
    )
    uom: Mapped[Optional["UnitOfMeasure"]] = relationship(back_populates="products")


__all__ = [
    "Partner",
    "Product",
    "ProductCategory",
    "UnitOfMeasure",
    "Warehouse",
]
