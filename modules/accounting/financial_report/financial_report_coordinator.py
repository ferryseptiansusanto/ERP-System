# ---- file: modules/accounting/financial_report/financial_report_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.accounting.financial_report.financial_report_logic import (
    FinancialReportLogic,
)
from modules.accounting.financial_report.financial_report_state import (
    FinancialReportState,
)
from modules.accounting.financial_report.financial_report_view import (

    FinancialReportView,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class FinancialReportCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = FinancialReportState()
        self.logic = FinancialReportLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = FinancialReportView(
            page=self.page, state=self.state, logic=self.logic
        )

    @property
    def module_id(self) -> str:
        return "accounting_financial_report"

    @property
    def title(self) -> str:
        return "Laporan Keuangan"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.BAR_CHART

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
