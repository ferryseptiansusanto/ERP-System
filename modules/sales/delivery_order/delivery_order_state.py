# ---- file: modules/sales/delivery_order/delivery_order_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import List

from modules.sales.sales_options import (
    CustomerOption,
    ProductOption,
    WarehouseOption,
)


@dataclass
class DeliveryOrderSnapshot:
    """Lightweight snapshot of a delivery order for UI rendering."""

    id: UUID
    code: str
    delivery_date: str
    customer_name: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str


@dataclass
class DeliveryOrderState:
    """In-memory state for the Delivery Order module."""

    orders: List[DeliveryOrderSnapshot] = field(default_factory=list)
    customers: List[CustomerOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
