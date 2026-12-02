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
    #: ISO-4217 currency the invoice is denominated in.
    currency: str
    #: Rate used to translate ``total_amount`` into the functional currency.
    exchange_rate: Decimal
    #: ``total_amount`` in the entity's functional currency.
    amount_in_base_ccy: Decimal


@dataclass
class InvoiceState:
    """In-memory state for the Customer Invoice module."""

    invoices: List[InvoiceSnapshot] = field(default_factory=list)
    customers: List[CustomerOption] = field(default_factory=list)
    products: List[ProductOption] = field(default_factory=list)
    search_query: str = ""
    #: Functional currency of the active company; prefills the dialog.
    functional_currency: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
