# ---- file: modules/sales/quotation/quotation_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.sales.quotation.quotation_logic import QuotationLogic
from modules.sales.quotation.quotation_state import QuotationState
from modules.sales.quotation.quotation_view import QuotationView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class QuotationCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = QuotationState()
        self.logic = QuotationLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = QuotationView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "sales_quotation"

    @property
    def title(self) -> str:
        return "Quotation"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.DESCRIPTION

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
