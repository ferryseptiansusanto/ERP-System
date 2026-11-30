# ---- file: modules/inventory/stock_opname/stock_opname_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.inventory.stock_opname.stock_opname_logic import StockOpnameLogic
from modules.inventory.stock_opname.stock_opname_state import StockOpnameState
from modules.inventory.stock_opname.stock_opname_view import StockOpnameView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class StockOpnameCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = StockOpnameState()
        self.logic = StockOpnameLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = StockOpnameView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "inventory_stock_opname"

    @property
    def title(self) -> str:
        return "Stock Opname"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.FACT_CHECK

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
