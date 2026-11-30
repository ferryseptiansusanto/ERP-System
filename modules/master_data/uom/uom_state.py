# ---- file: modules/master_data/uom/uom_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List


@dataclass
class UomSnapshot:
    """Lightweight snapshot of a unit of measure for UI rendering."""

    id: UUID
    code: str
    name: str
    ratio_to_base: Decimal
    is_active: bool


@dataclass
class UomState:
    """In-memory state for the Unit of Measure module."""

    uoms: List[UomSnapshot] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
