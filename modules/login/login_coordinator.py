from typing import Callable, Optional
import flet as ft
from core.base_module import BaseModule
from model.models import User
from modules.login.login_state import LoginState
from modules.login.login_logic import LoginLogic
from modules.login.login_view import LoginView


class LoginCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        on_login_success: Optional[Callable[[User], None]] = None,
    ) -> None:
        self.page = page
        self._external_on_login_success = on_login_success
        self.state = LoginState()
        self.logic = LoginLogic(
            state=self.state,
            on_change=self._on_state_change,
            on_login_success=self._on_login_success,
        )
        self.view = LoginView(state=self.state, logic=self.logic)

    def module_id(self) -> str:
        return "login"

    @property
    def title(self) -> str:
        return "Login"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.EXTENSION

    def get_main_view(self) -> ft.Control:
        return self.view

    def _on_state_change(self) -> None:
        # Sync the view with the updated state and refresh the Flet page
        if hasattr(self.view, "update_from_state"):
            self.view.update_from_state(self.state)
        self.page.update()

    def _on_login_success(self, user: User) -> None:
        if self._external_on_login_success:
            self._external_on_login_success(user)