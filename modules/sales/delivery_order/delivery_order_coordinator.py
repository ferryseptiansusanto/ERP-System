# ---- file: modules/sales/delivery_order/delivery_order_coordinator.py ----
from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.sales.delivery_order.delivery_order_logic import DeliveryOrderLogic
from modules.sales.delivery_order.delivery_order_state import DeliveryOrderState
from modules.sales.delivery_order.delivery_order_view import DeliveryOrderView


class DeliveryOrderCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = DeliveryOrderState()
        self.logic = DeliveryOrderLogic(state=self.state, on_change=self._on_state_change)
        self.view = DeliveryOrderView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "sales_delivery_order"

    @property
    def title(self) -> str:
        return "Delivery Order"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.LOCAL_SHIPPING

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
