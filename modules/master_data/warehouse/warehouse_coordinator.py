# ---- file: modules/master_data/warehouse/warehouse_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.access_scope import AccessScope
from core.base_module import BaseModule
from modules.master_data.warehouse.warehouse_logic import WarehouseLogic
from modules.master_data.warehouse.warehouse_state import WarehouseState
from modules.master_data.warehouse.warehouse_view import WarehouseView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class WarehouseCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.scope = scope
        self.permissions = permissions
        self.state = WarehouseState()
        self.logic = WarehouseLogic(
            state=self.state,
            on_change=self._on_state_change,
            scope=scope,
            permissions=permissions,
        )
        self.view = WarehouseView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "master_data_warehouse"

    @property
    def title(self) -> str:
        return "Gudang"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.WAREHOUSE

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
