# ---- file: modules/master_data/uom/uom_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.master_data.uom.uom_logic import UomLogic
from modules.master_data.uom.uom_state import UomState
from modules.master_data.uom.uom_view import UomView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class UomCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = UomState()
        self.logic = UomLogic(
            state=self.state,
            on_change=self._on_state_change,
            permissions=permissions,
        )
        self.view = UomView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "master_data_uom"

    @property
    def title(self) -> str:
        return "Satuan (UoM)"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.STRAIGHTEN

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
