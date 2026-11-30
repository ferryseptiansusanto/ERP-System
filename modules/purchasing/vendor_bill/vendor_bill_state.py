# ---- file: modules/purchasing/vendor_bill/vendor_bill_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from modules.purchasing.purchasing_options import ProductOption, VendorOption


@dataclass
class VendorBillSnapshot:
    """Lightweight snapshot of a vendor bill for UI rendering."""

    id: UUID
    code: str
    bill_date: str
    due_date: str
    vendor_name: str
    status: str
    note: str
    lines_summary: str
    total_amount: Decimal


@dataclass
class VendorBillState:
    """In-memory state for the Vendor Bill module."""

    bills: List[VendorBillSnapshot] = field(default_factory=list)
    vendors: List[VendorOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
