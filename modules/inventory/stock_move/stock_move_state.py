# ---- file: modules/inventory/stock_move/stock_move_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List


@dataclass
class ProductOption:
    """Lightweight snapshot of a product for UI rendering."""

    id: UUID
    sku: str
    name: str


@dataclass
class WarehouseOption:
    """Lightweight snapshot of a warehouse for UI rendering."""

    id: UUID
    code: str
    name: str


@dataclass
class StockMoveSnapshot:
    """Lightweight snapshot of a stock move for UI rendering."""

    id: UUID
    code: str
    move_type: str
    warehouse_name: str
    destination_warehouse_name: str
    reference: str
    note: str
    lines_summary: str


@dataclass
class StockMoveState:
    """In-memory state for the Stock Move module."""

    moves: List[StockMoveSnapshot] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
