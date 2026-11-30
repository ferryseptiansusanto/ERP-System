# ---- file: modules/master_data/warehouse/warehouse_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import List


@dataclass
class CompanyOption:
    """Lightweight snapshot of a company for UI rendering."""

    id: UUID
    code: str
    name: str


@dataclass
class WarehouseSnapshot:
    """Lightweight snapshot of a warehouse for UI rendering."""

    id: UUID
    code: str
    name: str
    company_id: UUID
    company_name: str
    is_active: bool


@dataclass
class WarehouseState:
    """In-memory state for the Warehouse module."""

    warehouses: List[WarehouseSnapshot] = field(default_factory=list)
    companies: List[CompanyOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
