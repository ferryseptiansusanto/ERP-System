# ---- file: modules/inventory/stock_card/stock_card_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import Product, Warehouse
from modules.inventory.inventory_service import get_on_hand, get_stock_card_rows
from modules.inventory.stock_card.stock_card_state import (
    ProductOption,
    StockCardRow,
    StockCardState,
    WarehouseOption,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class StockCardLogic(BaseLogic):
    """Business logic and data access for the Stock Card (Kartu Stok) module."""

    module_id = "inventory_stock_card"

    def __init__(
        self,
        state: StockCardState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(
            state, on_change, permissions=permissions, scope=scope
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load products and warehouses, then rebuild the stock card."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
        except Exception:
            logger.exception("Failed to load stock card filters")
            self.state.error_message = "Gagal memuat filter kartu stok."
            self.state.is_loading = False
            self._notify()
            return
        self.state.is_loading = False
        self._load_card()

    def set_product(self, product_id: Optional[UUID]) -> None:
        """Select a product and reload the card."""
        self.state.selected_product_id = product_id
        self._load_card()

    def set_warehouse(self, warehouse_id: Optional[UUID]) -> None:
        """Select a warehouse and reload the card."""
        self.state.selected_warehouse_id = warehouse_id
        self._load_card()

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_card(self) -> None:
        self.state.error_message = ""
        self.state.on_hand = Decimal("0")
        self.state.card_rows = []

        if self.state.selected_product_id is None:
            self._notify()
            return

        try:
            with get_db_session() as session:
                product_id = self.state.selected_product_id
                warehouse_id = self.state.selected_warehouse_id
                self.state.on_hand = get_on_hand(
                    session, product_id, warehouse_id, scope=self.scope
                )
                rows = get_stock_card_rows(
                    session, product_id, warehouse_id, scope=self.scope
                )
                self.state.card_rows = [
                    StockCardRow(
                        move_type=row["move_type"],
                        code=row["code"],
                        reference=row["reference"],
                        warehouse_name=row["warehouse_name"],
                        destination_warehouse_name=row["destination_warehouse_name"],
                        quantity=row["quantity"],
                        balance=row["balance"],
                    )
                    for row in rows
                ]
        except Exception:
            logger.exception("Failed to load stock card rows")
            self.state.error_message = "Gagal memuat kartu stok."
        self._notify()

    def _load_products(self, session: Session) -> List[ProductOption]:
        # scope-exempt: Product adalah master data global (tanpa company_id).
        products = session.query(Product).order_by(Product.name).all()
        return [
            ProductOption(id=product.id, sku=product.sku, name=product.name)
            for product in products
        ]

    def _load_warehouses(self, session: Session) -> List[WarehouseOption]:
        query = session.query(Warehouse).order_by(Warehouse.name)
        query = self.scope.apply_company(query, Warehouse)
        warehouses = query.all()
        return [
            WarehouseOption(id=warehouse.id, code=warehouse.code, name=warehouse.name)
            for warehouse in warehouses
        ]

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
