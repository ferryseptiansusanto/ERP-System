# ---- file: modules/purchasing/goods_receipt/goods_receipt_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import List

from modules.purchasing.purchasing_options import (
    ProductOption,
    VendorOption,
    WarehouseOption,
)


@dataclass
class GoodsReceiptSnapshot:
    """Lightweight snapshot of a goods receipt for UI rendering."""

    id: UUID
    code: str
    receipt_date: str
    vendor_name: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str


@dataclass
class GoodsReceiptState:
    """In-memory state for the Goods Receipt module."""

    receipts: List[GoodsReceiptSnapshot] = field(default_factory=list)
    vendors: List[VendorOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
