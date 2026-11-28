from __future__ import annotations

import flet as ft

from core.base_module import BaseModule
from modules.user_manager.user_logic import UserLogic
from modules.user_manager.user_state import UserState
from modules.user_manager.user_view import UserView


class UserCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = UserState()
        self.logic = UserLogic(state=self.state, on_change=self._on_state_change)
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
