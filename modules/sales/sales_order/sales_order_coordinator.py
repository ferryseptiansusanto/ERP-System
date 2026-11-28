# ---- file: modules/sales/sales_order/sales_order_coordinator.py ----
from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.sales.sales_order.sales_order_logic import SalesOrderLogic
from modules.sales.sales_order.sales_order_state import SalesOrderState
from modules.sales.sales_order.sales_order_view import SalesOrderView


class SalesOrderCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = SalesOrderState()
        self.logic = SalesOrderLogic(state=self.state, on_change=self._on_state_change)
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
