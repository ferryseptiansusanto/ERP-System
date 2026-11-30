# ---- file: modules/purchasing/vendor_bill/vendor_bill_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.purchasing.vendor_bill.vendor_bill_logic import VendorBillLogic
from modules.purchasing.vendor_bill.vendor_bill_state import VendorBillState
from modules.purchasing.vendor_bill.vendor_bill_view import VendorBillView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class VendorBillCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = VendorBillState()
        self.logic = VendorBillLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = VendorBillView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "purchasing_vendor_bill"

    @property
    def title(self) -> str:
        return "Vendor Bill"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.PAYMENTS

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
