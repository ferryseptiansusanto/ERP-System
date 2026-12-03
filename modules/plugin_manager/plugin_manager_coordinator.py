# ---- file: modules/plugin_manager/plugin_manager_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.plugin_manager.plugin_manager_state import PluginState
from modules.plugin_manager.plugin_manager_logic import PluginLogic
from modules.plugin_manager.plugin_manager_view import PluginView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class PluginCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.permissions = permissions
        self.state = PluginState()
        self.logic = PluginLogic(
            state=self.state,
            on_change=self._on_state_change,
            permissions=permissions,
        )
        self.view = PluginView(logic=self.logic)

    @property
    def module_id(self) -> str:
        return "plugin_manager"

    @property
    def title(self) -> str:
        return "Plugin Manager"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.EXTENSION

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()