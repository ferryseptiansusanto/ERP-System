# ---- file: modules/purchasing/purchase_order/purchase_order_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.purchasing.purchase_order.purchase_order_logic import PurchaseOrderLogic
from modules.purchasing.purchase_order.purchase_order_state import PurchaseOrderState
from modules.purchasing.purchase_order.purchase_order_view import PurchaseOrderView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class PurchaseOrderCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = PurchaseOrderState()
        self.logic = PurchaseOrderLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = PurchaseOrderView(
            page=self.page, state=self.state, logic=self.logic
        )

    @property
    def module_id(self) -> str:
        return "purchasing_purchase_order"

    @property
    def title(self) -> str:
        return "Purchase Order"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.SHOPPING_CART

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
