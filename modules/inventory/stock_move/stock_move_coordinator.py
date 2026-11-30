# ---- file: modules/inventory/stock_move/stock_move_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.inventory.stock_move.stock_move_logic import StockMoveLogic
from modules.inventory.stock_move.stock_move_state import StockMoveState
from modules.inventory.stock_move.stock_move_view import StockMoveView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class StockMoveCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = StockMoveState()
        self.logic = StockMoveLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = StockMoveView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "inventory_stock_move"

    @property
    def title(self) -> str:
        return "Mutasi Stok"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.SWAP_HORIZ

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
