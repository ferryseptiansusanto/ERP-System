# ---- file: modules/purchasing/goods_receipt/goods_receipt_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.purchasing.goods_receipt.goods_receipt_logic import GoodsReceiptLogic
from modules.purchasing.goods_receipt.goods_receipt_state import GoodsReceiptState
from modules.purchasing.goods_receipt.goods_receipt_view import GoodsReceiptView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class GoodsReceiptCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = GoodsReceiptState()
        self.logic = GoodsReceiptLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = GoodsReceiptView(
            page=self.page, state=self.state, logic=self.logic
        )

    @property
    def module_id(self) -> str:
        return "purchasing_goods_receipt"

    @property
    def title(self) -> str:
        return "Goods Receipt"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.INVENTORY

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
