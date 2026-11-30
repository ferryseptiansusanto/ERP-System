# ---- file: modules/master_data/product/product_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional


@dataclass
class CategoryOption:
    """Lightweight snapshot of a product category for UI rendering."""

    id: UUID
    code: str
    name: str


@dataclass
class UomOption:
    """Lightweight snapshot of a unit of measure for UI rendering."""

    id: UUID
    code: str
    name: str


@dataclass
class ProductSnapshot:
    """Lightweight snapshot of a product for UI rendering."""

    id: UUID
    sku: str
    name: str
    description: str
    category_id: Optional[UUID]
    category_name: str
    uom_id: Optional[UUID]
    uom_name: str
    is_sellable: bool
    is_purchasable: bool
    standard_cost: Decimal
    sale_price: Decimal
    is_active: bool


@dataclass
class ProductState:
    """In-memory state for the Product module."""

    products: List[ProductSnapshot] = field(default_factory=list)
    categories: List[CategoryOption] = field(default_factory=list)
    uoms: List[UomOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
