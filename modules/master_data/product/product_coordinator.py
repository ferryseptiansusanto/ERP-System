# ---- file: modules/master_data/product/product_coordinator.py ----
from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.master_data.product.product_logic import ProductLogic
from modules.master_data.product.product_state import ProductState
from modules.master_data.product.product_view import ProductView


class ProductCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = ProductState()
        self.logic = ProductLogic(state=self.state, on_change=self._on_state_change)
        self.view = ProductView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "master_data_product"

    @property
    def title(self) -> str:
        return "Master Product"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.INVENTORY_2

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
