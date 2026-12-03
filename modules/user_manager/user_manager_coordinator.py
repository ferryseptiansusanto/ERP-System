from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.user_manager.user_manager_logic import UserLogic
from modules.user_manager.user_manager_state import UserState
from modules.user_manager.user_manager_view import UserView


if TYPE_CHECKING:
    from core.permissions import EffectivePermissions
    from modules.login.login_state import UserSnapshot


class UserCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        current_user: Optional["UserSnapshot"] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = UserState()
        self.logic = UserLogic(
            state=self.state,
            on_change=self._on_state_change,
            current_user=current_user,
            permissions=permissions,
        )
        self.view = UserView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "user_manager"

    @property
    def title(self) -> str:
        return "Manajemen User"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.PEOPLE

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
