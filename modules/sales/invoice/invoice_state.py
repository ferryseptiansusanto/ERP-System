# ---- file: modules/sales/invoice/invoice_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from modules.sales.sales_options import CustomerOption, ProductOption


@dataclass
class InvoiceSnapshot:
    """Lightweight snapshot of a customer invoice for UI rendering."""

    id: UUID
    code: str
    invoice_date: str
    due_date: str
    customer_name: str
    status: str
    note: str
    lines_summary: str
    total_amount: Decimal


@dataclass
class InvoiceState:
    """In-memory state for the Customer Invoice module."""

    invoices: List[InvoiceSnapshot] = field(default_factory=list)
    customers: List[CustomerOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
