from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.role_manager.role_logic import RoleLogic
from modules.role_manager.role_state import RoleState
from modules.role_manager.role_view import RoleView


class RoleCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = RoleState()
        self.logic = RoleLogic(state=self.state, on_change=self._on_state_change)
        self.view = RoleView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "role_manager"

    @property
    def title(self) -> str:
        return "Role & Permission"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.BADGE

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
