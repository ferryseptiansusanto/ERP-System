# ---- file: modules/inventory/stock_card/stock_card_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional


@dataclass
class ProductOption:
    """Lightweight snapshot of a product for UI rendering."""

    id: int
    sku: str
    name: str


@dataclass
class WarehouseOption:
    """Lightweight snapshot of a warehouse for UI rendering."""

    id: int
    code: str
    name: str


@dataclass
class StockCardRow:
    """A single movement row shown on the stock card."""

    move_type: str
    code: str
    reference: str
    warehouse_name: str
    destination_warehouse_name: str
    quantity: Decimal
    balance: Decimal


@dataclass
class StockCardState:
    """In-memory state for the Stock Card module."""

    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    selected_product_id: Optional[int] = None
    selected_warehouse_id: Optional[int] = None
    on_hand: Decimal = Decimal("0")
    card_rows: List[StockCardRow] = field(default_factory=list)
    is_loading: bool = False
    error_message: str = ""
