# ---- file: modules/sales/quotation/quotation_state.py ----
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
class QuotationSnapshot:
    """Lightweight snapshot of a quotation for UI rendering."""

    id: UUID
    code: str
    quotation_date: str
    customer_name: str
    warehouse_name: str
    status: str
    note: str
    lines_summary: str
    total_amount: Decimal


@dataclass
class QuotationState:
    """In-memory state for the Quotation module."""

    quotations: List[QuotationSnapshot] = field(default_factory=list)
    customers: List[CustomerOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    warehouses: List[WarehouseOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
