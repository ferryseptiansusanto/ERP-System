# ---- file: modules/master_data/contact/contact_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List


@dataclass
class ContactSnapshot:
    """Lightweight snapshot of a partner (customer/vendor) for UI rendering."""

    id: UUID
    code: str
    name: str
    is_customer: bool
    is_vendor: bool
    tax_id: str
    email: str
    phone: str
    address: str
    payment_term_days: int
    credit_limit: Decimal
    is_active: bool


@dataclass
class ContactState:
    """In-memory state for the Contact (Customer & Vendor) module."""

    contacts: List[ContactSnapshot] = field(default_factory=list)
    search_query: str = ""
    type_filter: str = "all"  # all, customer, vendor
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
