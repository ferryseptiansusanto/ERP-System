# ---- file: modules/sales/sales_order/sales_order_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.sales.sales_order.sales_order_logic import SalesOrderLogic
from modules.sales.sales_order.sales_order_state import SalesOrderState
from modules.sales.sales_order.sales_order_view import SalesOrderView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class SalesOrderCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = SalesOrderState()
        self.logic = SalesOrderLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = SalesOrderView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "sales_sales_order"

    @property
    def title(self) -> str:
        return "Sales Order"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.SHOPPING_CART

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
