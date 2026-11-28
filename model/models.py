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
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True),
        nullable=True,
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
    users: Mapped[List["User"]] = relationship(
        back_populates="role", foreign_keys="User.role_id"
    )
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

    role: Mapped[Optional["Role"]] = relationship(
        back_populates="users", foreign_keys="User.role_id"
    )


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


class Warehouse(AuditMixin, Base):
    __tablename__ = "warehouses"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    company_id: Mapped[int] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )

    company: Mapped["Company"] = relationship(back_populates="warehouses")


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


class ChartOfAccounts(AuditMixin, Base):
    __tablename__ = "chart_of_accounts"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_type: Mapped[AccountType] = mapped_column(
        Enum(AccountType), nullable=False
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )

    parent: Mapped[Optional["ChartOfAccounts"]] = relationship(
        remote_side="ChartOfAccounts.id", back_populates="children"
    )
    children: Mapped[List["ChartOfAccounts"]] = relationship(back_populates="parent")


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
        String(50), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("product_categories.id", ondelete="RESTRICT"), nullable=True
    )
    uom_id: Mapped[Optional[int]] = mapped_column(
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


# ==============================================================================
# 3. INVENTORY MODULE (Stock Move, Stock Opname)
# ==============================================================================


class StockMove(AuditMixin, Base):
    """Mutasi stok masuk/keluar/transfer/penyesuaian antar gudang."""

    __tablename__ = "stock_moves"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    move_type: Mapped[StockMoveType] = mapped_column(
        Enum(StockMoveType), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    destination_warehouse_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=True
    )
    reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DONE, nullable=False
    )

    warehouse: Mapped["Warehouse"] = relationship(
        foreign_keys="StockMove.warehouse_id"
    )
    destination_warehouse: Mapped[Optional["Warehouse"]] = relationship(
        foreign_keys="StockMove.destination_warehouse_id"
    )
    lines: Mapped[List["StockMoveLine"]] = relationship(
        back_populates="stock_move", cascade="all, delete-orphan"
    )


class StockMoveLine(Base):
    __tablename__ = "stock_move_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stock_move_id: Mapped[int] = mapped_column(
        ForeignKey("stock_moves.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    stock_move: Mapped["StockMove"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class StockOpname(AuditMixin, Base):
    """Header stock opname (penyesuaian fisik persediaan)."""

    __tablename__ = "stock_opnames"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    opname_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    warehouse: Mapped["Warehouse"] = relationship()
    lines: Mapped[List["StockOpnameLine"]] = relationship(
        back_populates="stock_opname", cascade="all, delete-orphan"
    )


class StockOpnameLine(Base):
    __tablename__ = "stock_opname_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stock_opname_id: Mapped[int] = mapped_column(
        ForeignKey("stock_opnames.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    system_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )
    actual_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    stock_opname: Mapped["StockOpname"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


# ==============================================================================
# 4. PURCHASING MODULE (PR, PO, Goods Receipt, Vendor Bill)
# ==============================================================================


class PurchaseRequest(AuditMixin, Base):
    """Purchase Request (PR) — permintaan pembelian barang."""

    __tablename__ = "purchase_requests"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    request_date: Mapped[date] = mapped_column(Date, nullable=False)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_request_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    purchase_request: Mapped["PurchaseRequest"] = relationship(
        back_populates="lines"
    )
    product: Mapped["Product"] = relationship()


class PurchaseOrder(AuditMixin, Base):
    """Purchase Order (PO) — pesanan pembelian ke vendor."""

    __tablename__ = "purchase_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    vendor_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_request_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_order_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class GoodsReceipt(AuditMixin, Base):
    """Goods Receipt (GRN) — penerimaan barang dari vendor."""

    __tablename__ = "goods_receipts"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_order_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    vendor_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    goods_receipt_id: Mapped[int] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    goods_receipt: Mapped["GoodsReceipt"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class VendorBill(AuditMixin, Base):
    """Vendor Bill — tagihan/utang dari vendor (Accounts Payable)."""

    __tablename__ = "vendor_bills"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    vendor_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    purchase_order_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vendor_bill_id: Mapped[int] = mapped_column(
        ForeignKey("vendor_bills.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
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


# ==============================================================================
# 5. SALES MODULE (Quotation, Sales Order, Delivery Order, Customer Invoice)
# ==============================================================================


class Quotation(AuditMixin, Base):
    """Quotation — penawaran harga ke customer."""

    __tablename__ = "quotations"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    quotation_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[int] = mapped_column(
        ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    quotation: Mapped["Quotation"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class SalesOrder(AuditMixin, Base):
    """Sales Order (SO) — pesanan penjualan dari customer."""

    __tablename__ = "sales_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    quotation_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sales_order_id: Mapped[int] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0"), nullable=False
    )

    sales_order: Mapped["SalesOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class DeliveryOrder(AuditMixin, Base):
    """Delivery Order (DO) — surat jalan pengiriman ke customer."""

    __tablename__ = "delivery_orders"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    sales_order_id: Mapped[Optional[int]] = mapped_column(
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    delivery_order_id: Mapped[int] = mapped_column(
        ForeignKey("delivery_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    delivery_order: Mapped["DeliveryOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class CustomerInvoice(AuditMixin, Base):
    """Customer Invoice — faktur/tagihan penjualan (Accounts Receivable)."""

    __tablename__ = "customer_invoices"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    sales_order_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Partner"] = relationship(
        foreign_keys="CustomerInvoice.customer_id"
    )
    sales_order: Mapped[Optional["SalesOrder"]] = relationship()
    lines: Mapped[List["CustomerInvoiceLine"]] = relationship(
        back_populates="customer_invoice", cascade="all, delete-orphan"
    )


class CustomerInvoiceLine(Base):
    __tablename__ = "customer_invoice_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_invoice_id: Mapped[int] = mapped_column(
        ForeignKey("customer_invoices.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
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


# ==============================================================================
# 6. ACCOUNTING MODULE (Journal Entry, General Ledger, Financial Reports)
# ==============================================================================


class JournalEntry(AuditMixin, Base):
    """Journal entry header (jurnal umum)."""

    __tablename__ = "journal_entries"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.DRAFT, nullable=False
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    lines: Mapped[List["JournalEntryLine"]] = relationship(
        back_populates="journal_entry", cascade="all, delete-orphan"
    )


class JournalEntryLine(Base):
    __tablename__ = "journal_entry_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    journal_entry_id: Mapped[int] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[int] = mapped_column(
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