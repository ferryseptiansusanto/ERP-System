# ---- file: modules/inventory/stock_opname/stock_opname_state.py ----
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
class StockOpnameSnapshot:
    """Lightweight snapshot of a stock opname for UI rendering."""

    id: UUID
    code: str
    warehouse_name: str
    opname_date: str
    status: str
    note: str
    lines_summary: str


@dataclass
class StockOpnameState:
    """In-memory state for the Stock Opname module."""

    opnames: List[StockOpnameSnapshot] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
