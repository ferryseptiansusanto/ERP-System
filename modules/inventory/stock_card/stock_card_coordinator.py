# ---- file: modules/inventory/stock_card/stock_card_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.inventory.stock_card.stock_card_logic import StockCardLogic
from modules.inventory.stock_card.stock_card_state import StockCardState
from modules.inventory.stock_card.stock_card_view import StockCardView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class StockCardCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = StockCardState()
        self.logic = StockCardLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = StockCardView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "inventory_stock_card"

    @property
    def title(self) -> str:
        return "Kartu Stok"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.RECEIPT_LONG

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
