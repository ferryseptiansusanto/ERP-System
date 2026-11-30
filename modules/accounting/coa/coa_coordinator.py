# ---- file: modules/accounting/coa/coa_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.accounting.coa.coa_logic import CoaLogic
from modules.accounting.coa.coa_state import CoaState
from modules.accounting.coa.coa_view import CoaView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class CoaCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = CoaState()
        self.logic = CoaLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = CoaView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "accounting_coa"

    @property
    def title(self) -> str:
        return "Chart of Accounts"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.ACCOUNT_TREE

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
