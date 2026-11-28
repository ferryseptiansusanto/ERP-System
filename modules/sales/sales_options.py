# ---- file: modules/sales/sales_options.py ----
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ProductOption:
    """Lightweight snapshot of a product for UI rendering."""

    id: int
    sku: str
    name: str


@dataclass
class WarehouseOption:
    """Lightweight snapshot of a warehouse for UI rendering."""

    id: int
    code: str
    name: str


@dataclass
class CustomerOption:
    """Lightweight snapshot of a customer for UI rendering."""

    id: int
    code: str
    name: str
