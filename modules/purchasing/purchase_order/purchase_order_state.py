# ---- file: modules/purchasing/purchase_order/purchase_order_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from modules.purchasing.purchasing_options import (
    ProductOption,
    VendorOption,
    WarehouseOption,
)


@dataclass
class PurchaseOrderSnapshot:
    """Lightweight snapshot of a purchase order for UI rendering."""

    id: UUID
    code: str
    order_date: str
    vendor_name: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str
    total_amount: Decimal


@dataclass
class PurchaseOrderState:
    """In-memory state for the Purchase Order module."""

    orders: List[PurchaseOrderSnapshot] = field(default_factory=list)
    vendors: List[VendorOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
