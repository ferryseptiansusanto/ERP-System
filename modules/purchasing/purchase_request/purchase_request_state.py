# ---- file: modules/purchasing/purchase_request/purchase_request_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import List

from modules.purchasing.purchasing_options import ProductOption, WarehouseOption


@dataclass
class PurchaseRequestSnapshot:
    """Lightweight snapshot of a purchase request for UI rendering."""

    id: UUID
    code: str
    request_date: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str


@dataclass
class PurchaseRequestState:
    """In-memory state for the Purchase Request module."""

    requests: List[PurchaseRequestSnapshot] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
