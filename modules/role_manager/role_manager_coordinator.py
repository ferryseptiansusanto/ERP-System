from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.role_manager.role_manager_logic import RoleLogic
from modules.role_manager.role_manager_state import RoleState
from modules.role_manager.role_manager_view import RoleView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions
    from modules.login.login_state import UserSnapshot


class RoleCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        current_user: Optional["UserSnapshot"] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = RoleState()
        self.logic = RoleLogic(
            state=self.state,
            on_change=self._on_state_change,
            current_user=current_user,
            permissions=permissions,
        )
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
