"""Sales domain: quotations, orders, delivery orders, customer invoices."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base, BranchScopedMixin, DocumentStatus


class Quotation(AuditMixin, BranchScopedMixin, Base):
    """Quotation — penawaran harga ke customer."""

    __tablename__ = "quotations"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    quotation_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True
    )
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Partner"] = relationship(foreign_keys="Quotation.customer_id")
    warehouse: Mapped[Optional["Warehouse"]] = relationship()
    lines: Mapped[List["QuotationLine"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan"
    )


class QuotationLine(Base):
    __tablename__ = "quotation_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    quotation_id: Mapped[UUID] = mapped_column(
        ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    quotation: Mapped["Quotation"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class SalesOrder(AuditMixin, BranchScopedMixin, Base):
    """Sales Order (SO) — pesanan penjualan dari customer."""

    __tablename__ = "sales_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    quotation_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Partner"] = relationship(foreign_keys="SalesOrder.customer_id")
    warehouse: Mapped["Warehouse"] = relationship()
    quotation: Mapped[Optional["Quotation"]] = relationship()
    lines: Mapped[List["SalesOrderLine"]] = relationship(
        back_populates="sales_order", cascade="all, delete-orphan"
    )


class SalesOrderLine(Base):
    __tablename__ = "sales_order_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    sales_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    sales_order: Mapped["SalesOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class DeliveryOrder(AuditMixin, BranchScopedMixin, Base):
    """Delivery Order (DO) — surat jalan pengiriman ke customer."""

    __tablename__ = "delivery_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    sales_order_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Partner"] = relationship(foreign_keys="DeliveryOrder.customer_id")
    warehouse: Mapped["Warehouse"] = relationship()
    sales_order: Mapped[Optional["SalesOrder"]] = relationship()
    lines: Mapped[List["DeliveryOrderLine"]] = relationship(
        back_populates="delivery_order", cascade="all, delete-orphan"
    )


class DeliveryOrderLine(Base):
    __tablename__ = "delivery_order_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    delivery_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("delivery_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    delivery_order: Mapped["DeliveryOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class CustomerInvoice(AuditMixin, BranchScopedMixin, Base):
    """Customer Invoice — faktur/tagihan penjualan (Accounts Receivable).

    The document is denominated in ``currency`` and stores its total twice: in
    that currency (``total_amount``) and translated to the entity's functional
    currency at the invoice date ``(exchange_rate)``. Consolidation and the
    ledger always read ``amount_in_base_ccy``, so a USD invoice is never mixed
    with an IDR one (``21-multi-currency.md``).
    """

    __tablename__ = "customer_invoices"
    __table_args__ = (
        # ``BranchScopedMixin`` declares the composite (branch_id, company_id)
        # key through ``__table_args__``; a class-level definition overrides the
        # mixin, so the key is repeated here alongside the currency guards.
        ForeignKeyConstraint(
            ["branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_branch_scoped_branch_company",
        ),
        CheckConstraint(
            "char_length(currency) = 3",
            name="ck_customer_invoice_currency_code",
        ),
        CheckConstraint(
            "exchange_rate > 0", name="ck_customer_invoice_exchange_rate"
        ),
        CheckConstraint(
            "total_amount >= 0 AND amount_in_base_ccy >= 0",
            name="ck_customer_invoice_amounts",
        ),
    )

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    sales_order_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: ISO-4217 currency the invoice is denominated in.
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: Rate that translated ``total_amount`` into the functional currency.
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    #: Sum of the lines, in ``currency``.
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    #: ``total_amount`` in the entity's functional currency.
    amount_in_base_ccy: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False
    )

    customer: Mapped["Partner"] = relationship(
        foreign_keys="CustomerInvoice.customer_id"
    )
    sales_order: Mapped[Optional["SalesOrder"]] = relationship()
    lines: Mapped[List["CustomerInvoiceLine"]] = relationship(
        back_populates="customer_invoice", cascade="all, delete-orphan"
    )


class CustomerInvoiceLine(Base):
    __tablename__ = "customer_invoice_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    customer_invoice_id: Mapped[UUID] = mapped_column(
        ForeignKey("customer_invoices.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("1"), nullable=False
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    customer_invoice: Mapped["CustomerInvoice"] = relationship(
        back_populates="lines"
    )
    product: Mapped["Product"] = relationship()


__all__ = [
    "CustomerInvoice",
    "CustomerInvoiceLine",
    "DeliveryOrder",
    "DeliveryOrderLine",
    "Quotation",
    "QuotationLine",
    "SalesOrder",
    "SalesOrderLine",
]
