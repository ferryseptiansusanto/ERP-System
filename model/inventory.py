"""Inventory domain: stock moves, stock opname, and their lines."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import Date, Enum, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import (
    AuditMixin,
    Base,
    BranchScopedMixin,
    DocumentStatus,
    StockMoveType,
)


class StockMove(AuditMixin, BranchScopedMixin, Base):
    """Mutasi stok masuk/keluar/transfer/penyesuaian antar gudang."""

    __tablename__ = "stock_moves"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    move_type: Mapped[StockMoveType] = mapped_column(
        Enum(StockMoveType), nullable=False
    )
    warehouse_id: Mapped[UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    destination_warehouse_id: Mapped[Optional[UUID]] = mapped_column(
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

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    stock_move_id: Mapped[UUID] = mapped_column(
        ForeignKey("stock_moves.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    stock_move: Mapped["StockMove"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()


class StockOpname(AuditMixin, BranchScopedMixin, Base):
    """Header stock opname (penyesuaian fisik persediaan)."""

    __tablename__ = "stock_opnames"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    warehouse_id: Mapped[UUID] = mapped_column(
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

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    stock_opname_id: Mapped[UUID] = mapped_column(
        ForeignKey("stock_opnames.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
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


__all__ = [
    "StockMove",
    "StockMoveLine",
    "StockOpname",
    "StockOpnameLine",
]
