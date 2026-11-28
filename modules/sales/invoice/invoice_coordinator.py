# ---- file: modules/sales/invoice/invoice_coordinator.py ----
from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.sales.invoice.invoice_logic import InvoiceLogic
from modules.sales.invoice.invoice_state import InvoiceState
from modules.sales.invoice.invoice_view import InvoiceView


class InvoiceCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = InvoiceState()
        self.logic = InvoiceLogic(state=self.state, on_change=self._on_state_change)
        self.view = InvoiceView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "sales_invoice"

    @property
    def title(self) -> str:
        return "Invoice"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.RECEIPT_LONG

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
