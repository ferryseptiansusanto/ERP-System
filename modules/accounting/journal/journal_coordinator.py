# ---- file: modules/accounting/journal/journal_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope

from core.base_module import BaseModule
from modules.accounting.journal.journal_logic import JournalLogic
from modules.accounting.journal.journal_state import JournalState
from modules.accounting.journal.journal_view import JournalView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions



class JournalCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = JournalState()
        self.logic = JournalLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = JournalView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "accounting_journal"

    @property
    def title(self) -> str:
        return "Jurnal Umum"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.RECEIPT_LONG

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
