"""Purchasing domain: requests, orders, goods receipts, and vendor bills."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Date, Enum, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base, BranchScopedMixin, DocumentStatus


class PurchaseRequest(AuditMixin, BranchScopedMixin, Base):
    """Purchase Request (PR) — permintaan pembelian barang."""

    __tablename__ = "purchase_requests"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    request_date: Mapped[date] = mapped_column(Date, nullable=False)
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    warehouse: Mapped["Warehouse"] = relationship()
    requested_by: Mapped[Optional["User"]] = relationship(
        foreign_keys="PurchaseRequest.requested_by_id"
    )
    lines: Mapped[List["PurchaseRequestLine"]] = relationship(
        back_populates="purchase_request", cascade="all, delete-orphan"
    )


class PurchaseRequestLine(Base):
    __tablename__ = "purchase_request_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    purchase_request_id: Mapped[UUID] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    purchase_request: Mapped["PurchaseRequest"] = relationship(
        back_populates="lines"
    )
    product: Mapped["Product"] = relationship()


class PurchaseOrder(AuditMixin, BranchScopedMixin, Base):
    """Purchase Order (PO) — pesanan pembelian ke vendor."""

    __tablename__ = "purchase_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    vendor_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_request_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    vendor: Mapped["Partner"] = relationship(foreign_keys="PurchaseOrder.vendor_id")
    warehouse: Mapped["Warehouse"] = relationship()
    purchase_request: Mapped[Optional["PurchaseRequest"]] = relationship()
    lines: Mapped[List["PurchaseOrderLine"]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    purchase_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class GoodsReceipt(AuditMixin, BranchScopedMixin, Base):
    """Goods Receipt (GRN) — penerimaan barang dari vendor."""

    __tablename__ = "goods_receipts"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    vendor_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    purchase_order: Mapped[Optional["PurchaseOrder"]] = relationship()
    vendor: Mapped["Partner"] = relationship(foreign_keys="GoodsReceipt.vendor_id")
    warehouse: Mapped["Warehouse"] = relationship()
    lines: Mapped[List["GoodsReceiptLine"]] = relationship(
        back_populates="goods_receipt", cascade="all, delete-orphan"
    )


class GoodsReceiptLine(Base):
    __tablename__ = "goods_receipt_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    goods_receipt_id: Mapped[UUID] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    goods_receipt: Mapped["GoodsReceipt"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class VendorBill(AuditMixin, BranchScopedMixin, Base):
    """Vendor Bill — tagihan/utang dari vendor (Accounts Payable)."""

    __tablename__ = "vendor_bills"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    vendor_id: Mapped[UUID] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    vendor: Mapped["Partner"] = relationship(foreign_keys="VendorBill.vendor_id")
    purchase_order: Mapped[Optional["PurchaseOrder"]] = relationship()
    lines: Mapped[List["VendorBillLine"]] = relationship(
        back_populates="vendor_bill", cascade="all, delete-orphan"
    )


class VendorBillLine(Base):
    __tablename__ = "vendor_bill_lines"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    vendor_bill_id: Mapped[UUID] = mapped_column(
        ForeignKey("vendor_bills.id", ondelete="CASCADE"), nullable=False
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

    vendor_bill: Mapped["VendorBill"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


__all__ = [
    "GoodsReceipt",
    "GoodsReceiptLine",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "PurchaseRequest",
    "PurchaseRequestLine",
    "VendorBill",
    "VendorBillLine",
]
