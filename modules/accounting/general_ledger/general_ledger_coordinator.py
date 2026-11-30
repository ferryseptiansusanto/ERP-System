# ---- file: modules/accounting/general_ledger/general_ledger_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.accounting.general_ledger.general_ledger_logic import GeneralLedgerLogic
from modules.accounting.general_ledger.general_ledger_state import GeneralLedgerState
from modules.accounting.general_ledger.general_ledger_view import GeneralLedgerView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class GeneralLedgerCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = GeneralLedgerState()
        self.logic = GeneralLedgerLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = GeneralLedgerView(
            page=self.page, state=self.state, logic=self.logic
        )

    @property
    def module_id(self) -> str:
        return "accounting_general_ledger"

    @property
    def title(self) -> str:
        return "Buku Besar"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.ACCOUNT_BALANCE_WALLET

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
