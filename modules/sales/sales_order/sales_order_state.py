# ---- file: modules/sales/sales_order/sales_order_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from modules.sales.sales_options import (
    CustomerOption,
    ProductOption,
    WarehouseOption,
)


@dataclass
class SalesOrderSnapshot:
    """Lightweight snapshot of a sales order for UI rendering."""

    id: UUID
    code: str
    order_date: str
    customer_name: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str
    total_amount: Decimal


@dataclass
class SalesOrderState:
    """In-memory state for the Sales Order module."""

    orders: List[SalesOrderSnapshot] = field(default_factory=list)
    customers: List[CustomerOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
