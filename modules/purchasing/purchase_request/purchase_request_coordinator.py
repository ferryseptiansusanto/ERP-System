# ---- file: modules/purchasing/purchase_request/purchase_request_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.purchasing.purchase_request.purchase_request_logic import (
    PurchaseRequestLogic,
)
from modules.purchasing.purchase_request.purchase_request_state import (
    PurchaseRequestState,
)
from modules.purchasing.purchase_request.purchase_request_view import (

    PurchaseRequestView,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class PurchaseRequestCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = PurchaseRequestState()
        self.logic = PurchaseRequestLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = PurchaseRequestView(
            page=self.page, state=self.state, logic=self.logic
        )

    @property
    def module_id(self) -> str:
        return "purchasing_purchase_request"

    @property
    def title(self) -> str:
        return "Purchase Request"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.REQUEST_QUOTE

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
